"""Checks that every part of the application is working.

Each check returns a status, one sentence, and a fix when something is wrong. A
check never raises an error: a broken part must not hide the others.
"""

import logging
import platform
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

import psutil
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from clipforge import __version__
from clipforge.core.config import Settings
from clipforge.core.processes import ProgramNotFoundError, run_command
from clipforge.db.migrations import applied_revision, latest_revision
from clipforge.db.models import JobQueue
from clipforge.db.session import get_engine
from clipforge.db.types import utc_now
from clipforge.jobs import presence
from clipforge.schemas.system import CheckStatus, Fact, SystemCheck, SystemReport

logger = logging.getLogger(__name__)

GIB = 1024**3
_WORST_FIRST = (CheckStatus.ERROR, CheckStatus.WARNING, CheckStatus.OK)


def _gib(size: float) -> str:
    return f"{size / GIB:.1f} GB"


def _processor_name() -> str:
    if sys.platform == "win32":
        import winreg

        path = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
                return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    return platform.processor() or platform.machine()


def check_computer(settings: Settings) -> SystemCheck:
    memory = psutil.virtual_memory()
    return SystemCheck(
        id="computer",
        title="Computer",
        status=CheckStatus.OK,
        summary=_processor_name(),
        facts=[
            Fact(label="System", value=f"{platform.system()} {platform.release()}"),
            Fact(label="Processor threads", value=str(psutil.cpu_count() or "unknown")),
            Fact(label="Memory", value=_gib(memory.total)),
            Fact(label="Free memory", value=_gib(memory.available)),
        ],
    )


def check_disk(settings: Settings) -> SystemCheck:
    disk = shutil.disk_usage(settings.data_dir)
    status, summary, fix = CheckStatus.OK, f"{_gib(disk.free)} free", ""
    if disk.free < settings.min_free_disk_gb * GIB:
        status = CheckStatus.ERROR
        summary = f"Only {_gib(disk.free)} free"
        fix = f"Free some space. ClipForge always keeps {settings.min_free_disk_gb} GB unused."
    elif settings.data_dir_is_synced:
        status = CheckStatus.WARNING
        summary = f"{_gib(disk.free)} free, but the data folder is synced to the cloud"
        fix = "Set CLIPFORGE_DATA_DIR in .env to a folder outside OneDrive."
    return SystemCheck(
        id="disk",
        title="Disk",
        status=status,
        summary=summary,
        fix=fix,
        facts=[
            Fact(label="Data folder", value=str(settings.data_dir)),
            Fact(label="Disk size", value=_gib(disk.total)),
            Fact(label="ClipForge limit", value=f"{settings.storage_quota_gb} GB"),
        ],
    )


def check_gpu(settings: Settings) -> SystemCheck:
    fields = "name,driver_version,memory.total,memory.used,temperature.gpu"
    problem = SystemCheck(
        id="gpu",
        title="Graphics card",
        status=CheckStatus.WARNING,
        summary="No NVIDIA GPU found. Work will run on the CPU, which is slower.",
        fix="If this computer has an NVIDIA GPU, install its latest driver from nvidia.com.",
    )
    try:
        result = run_command(
            settings.nvidia_smi_path,
            [f"--query-gpu={fields}", "--format=csv,noheader,nounits"],
            timeout=10,
        )
    except (ProgramNotFoundError, subprocess.TimeoutExpired):
        return problem
    first_line = result.stdout.strip().splitlines()[:1]
    values = [value.strip() for value in first_line[0].split(",")] if first_line else []
    if result.exit_code != 0 or len(values) != 5:
        return problem

    name, driver, total, used, temperature = values

    def megabytes(value: str) -> str:
        return f"{int(value) / 1024:.1f} GB" if value.isdigit() else "unknown"

    return SystemCheck(
        id="gpu",
        title="Graphics card",
        status=CheckStatus.OK,
        summary=name,
        facts=[
            Fact(label="GPU memory", value=megabytes(total)),
            Fact(label="In use", value=megabytes(used)),
            Fact(
                label="Temperature",
                value=f"{temperature} °C" if temperature.isdigit() else "unknown",
            ),
            Fact(label="Driver", value=driver),
        ],
    )


def _test_encode(settings: Settings, encoder: str) -> str | None:
    """Encode half a second of black vertical video. Returns the error, if any."""
    source = "color=black:size=1080x1920:rate=30:duration=0.5"
    result = run_command(
        settings.ffmpeg_path,
        [
            *("-hide_banner", "-v", "error"),
            *("-f", "lavfi", "-i", source),
            *("-pix_fmt", "yuv420p", "-c:v", encoder),
            *("-f", "null", "-"),
        ],
        timeout=30,
    )
    if result.exit_code == 0:
        return None
    lines = [line for line in result.stderr.splitlines() if line.strip()]
    # "[h264_nvenc @ 0x5624] Cannot load nvcuda.dll" -> "Cannot load nvcuda.dll"
    return re.sub(r"^\[[^\]]*\]\s*", "", lines[0]) if lines else f"exit code {result.exit_code}"


def check_ffmpeg(settings: Settings) -> SystemCheck:
    """FFmpeg and ffprobe are present, and at least one encoder really works."""
    versions = {}
    for label, program in (
        ("FFmpeg", settings.ffmpeg_path),
        ("ffprobe", settings.ffprobe_path),
    ):
        try:
            result = run_command(program, ["-version"], timeout=15)
        except (ProgramNotFoundError, subprocess.TimeoutExpired):
            return SystemCheck(
                id="ffmpeg",
                title="FFmpeg",
                status=CheckStatus.ERROR,
                summary=f"{label} was not found.",
                fix="Run: winget install Gyan.FFmpeg. Then open a new terminal and start again.",
            )
        # "ffmpeg version 8.0-full_build Copyright (c) ..." -> "8.0-full_build"
        words = result.stdout.split(maxsplit=3)
        versions[label] = words[2] if len(words) > 2 else "unknown"

    try:
        gpu_error = _test_encode(settings, "h264_nvenc")
        cpu_error = _test_encode(settings, "libx264")
    except subprocess.TimeoutExpired:
        gpu_error = cpu_error = "the test took longer than 30 seconds"

    status, fix = CheckStatus.OK, ""
    if gpu_error is None:
        summary = "Ready, with fast GPU encoding"
    elif cpu_error is None:
        status = CheckStatus.WARNING
        summary = "Ready, but only with slower CPU encoding"
        fix = "Update the NVIDIA driver to use GPU encoding. Everything still works without it."
        logger.info("The GPU encoder test failed", extra={"reason": gpu_error})
    else:
        status = CheckStatus.ERROR
        summary = "FFmpeg cannot create H.264 video."
        fix = "Install the full build: winget install Gyan.FFmpeg"
    return SystemCheck(
        id="ffmpeg",
        title="FFmpeg",
        status=status,
        summary=summary,
        fix=fix,
        facts=[
            Fact(label="FFmpeg version", value=versions["FFmpeg"]),
            Fact(label="ffprobe version", value=versions["ffprobe"]),
            Fact(label="GPU encoder test", value=f"Failed: {gpu_error}" if gpu_error else "Passed"),
            Fact(label="CPU encoder test", value=f"Failed: {cpu_error}" if cpu_error else "Passed"),
        ],
    )


def check_database(settings: Settings) -> SystemCheck:
    engine = get_engine()
    kind = {"sqlite": "SQLite", "postgresql": "PostgreSQL"}.get(engine.dialect.name, "Database")
    try:
        applied, latest = applied_revision(engine), latest_revision()
    except SQLAlchemyError as error:
        logger.warning("The database check failed", extra={"reason": str(error)})
        return SystemCheck(
            id="database",
            title="Database",
            status=CheckStatus.ERROR,
            summary=f"{kind} did not answer.",
            fix="Check CLIPFORGE_DATABASE_URL in .env, and that the database is running.",
        )
    up_to_date = applied == latest
    return SystemCheck(
        id="database",
        title="Database",
        status=CheckStatus.OK if up_to_date else CheckStatus.ERROR,
        summary=f"{kind} is ready" if up_to_date else "The database structure is out of date.",
        fix="" if up_to_date else "Stop ClipForge and run: .\\clipforge start",
        facts=[Fact(label="Structure version", value=f"{applied or 'none'} of {latest}")],
    )


def check_queue(settings: Settings) -> SystemCheck:
    """Redis answers, and both workers have announced themselves."""
    try:
        with presence.redis_client(settings) as client:
            version = str(client.info("server")["redis_version"])
            workers = presence.find_workers(client)
    except RedisError:
        return SystemCheck(
            id="queue",
            title="Job queue",
            status=CheckStatus.ERROR,
            summary="Redis is not running, so new jobs cannot start.",
            fix="Start Docker Desktop, then run: .\\clipforge start",
        )
    missing = [queue for queue in JobQueue if queue not in workers]
    facts = [Fact(label="Redis version", value=version)]
    for queue in JobQueue:
        worker = workers.get(queue)
        facts.append(
            Fact(
                label=f"{queue.upper()} worker",
                value=f"Running (process {worker.process_id})" if worker else "Not running",
            )
        )
    if missing:
        names = " and ".join(queue.upper() for queue in missing)
        return SystemCheck(
            id="queue",
            title="Job queue",
            status=CheckStatus.ERROR,
            summary=f"Redis is ready, but no {names} worker is running.",
            fix="Workers need a few seconds after a start. If this stays, check the terminal.",
            facts=facts,
        )
    return SystemCheck(
        id="queue",
        title="Job queue",
        status=CheckStatus.OK,
        summary="Redis and both workers are ready",
        facts=facts,
    )


Check = Callable[[Settings], SystemCheck]

CHECKS: tuple[Check, ...] = (
    check_gpu,
    check_ffmpeg,
    check_queue,
    check_database,
    check_disk,
    check_computer,
)

# The encoder test takes about a second, and its answer rarely changes.
_REMEMBERED = {check_ffmpeg}
_REMEMBER_SECONDS = 600
_memory: dict[Check, tuple[float, SystemCheck]] = {}
_memory_lock = Lock()


def _run(check: Check, settings: Settings, refresh: bool) -> SystemCheck:
    if check in _REMEMBERED and not refresh:
        remembered = _memory.get(check)
        if remembered and time.monotonic() - remembered[0] < _REMEMBER_SECONDS:
            return remembered[1]
    try:
        result = check(settings)
    except Exception:
        logger.exception("A system check failed", extra={"check": check.__name__})
        name = check.__name__.removeprefix("check_")
        return SystemCheck(
            id=name,
            title=name.capitalize(),
            status=CheckStatus.ERROR,
            summary="This check failed unexpectedly.",
            fix="The log file api.jsonl in the data folder has the details.",
        )
    if check in _REMEMBERED:
        with _memory_lock:
            _memory[check] = (time.monotonic(), result)
    return result


def build_report(settings: Settings, *, refresh: bool = False) -> SystemReport:
    """Run all checks at the same time and combine them."""
    with ThreadPoolExecutor(max_workers=len(CHECKS)) as pool:
        checks = list(pool.map(lambda check: _run(check, settings, refresh), CHECKS))
    worst = next(status for status in _WORST_FIRST if any(c.status == status for c in checks))
    return SystemReport(status=worst, version=__version__, checked_at=utc_now(), checks=checks)
