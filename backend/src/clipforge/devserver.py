"""Runs the whole application in one terminal: `python -m clipforge.devserver`.

It starts four programs (API, two workers, web page), shows their output with a
name in front, starts them again if they stop, and ends them all on Ctrl+C.
"""

import argparse
import contextlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import psutil

from clipforge.core.config import BACKEND_ROOT, REPOSITORY_ROOT, Settings, get_settings
from clipforge.core.processes import kill_process_tree

FRONTEND_ROOT = REPOSITORY_ROOT / "frontend"
COLOURS = {"api": "36", "gpu": "35", "cpu": "34", "web": "32", "clipforge": "33"}

# A new process group keeps Ctrl+C away from the programs, so this file decides
# the order in which everything stops.
if sys.platform == "win32":
    NEW_GROUP = subprocess.CREATE_NEW_PROCESS_GROUP
else:
    NEW_GROUP = 0

# A program that stops more often than this has a real problem, so restarting it
# again would only hide the message.
MAX_RESTARTS = 5
RESTART_WINDOW_SECONDS = 60

_print_lock = threading.Lock()


def say(name: str, text: str) -> None:
    with _print_lock:
        print(f"\x1b[{COLOURS[name]}m{name:>9}\x1b[0m | {text}", flush=True)


@dataclass
class Program:
    """One of the programs that make up the application."""

    name: str
    command: list[str]
    folder: Path
    process: subprocess.Popen[str] | None = None
    starts: deque[float] = field(default_factory=lambda: deque(maxlen=MAX_RESTARTS))

    def start(self) -> None:
        self.process = subprocess.Popen(  # noqa: S603 - fixed commands, no shell
            self.command,
            cwd=self.folder,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1", "FORCE_COLOR": "1"},
            process_group=0 if sys.platform != "win32" else None,
            creationflags=NEW_GROUP,
        )
        self.starts.append(time.monotonic())
        threading.Thread(target=self._show_output, args=(self.process,), daemon=True).start()

    def _show_output(self, process: subprocess.Popen[str]) -> None:
        assert process.stdout is not None  # noqa: S101
        for line in process.stdout:
            if text := line.rstrip():
                say(self.name, text)

    def has_stopped(self) -> bool:
        return self.process is not None and self.process.poll() is not None

    def stops_too_often(self) -> bool:
        return (
            len(self.starts) == MAX_RESTARTS
            and time.monotonic() - self.starts[0] < RESTART_WINDOW_SECONDS
        )

    def stop(self) -> None:
        if self.process is not None:
            kill_process_tree(self.process.pid)


def _programs(settings: Settings) -> list[Program]:
    python = sys.executable
    # Start Vite with Node directly. On Windows `npm run` adds a batch file that
    # asks "Terminate batch job (Y/N)?" on every stop.
    node = shutil.which("node") or "node"
    vite = FRONTEND_ROOT / "node_modules" / "vite" / "bin" / "vite.js"
    api = [python, "-m", "uvicorn", "clipforge.main:app"]
    api += ["--host", settings.api_host, "--port", str(settings.api_port)]
    api += ["--reload", "--reload-dir", str(BACKEND_ROOT / "src")]
    worker = [python, "-m", "clipforge.jobs.worker"]
    return [
        Program("api", api, BACKEND_ROOT),
        Program("gpu", [*worker, "gpu"], BACKEND_ROOT),
        Program("cpu", [*worker, "cpu"], BACKEND_ROOT),
        Program("web", [node, str(vite)], FRONTEND_ROOT),
    ]


def _port_is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        return probe.connect_ex(("127.0.0.1", port)) != 0


def _identity(pid: int) -> dict[str, float] | None:
    """A process ID with its start time, because Windows reuses IDs."""
    try:
        return {"pid": pid, "started": psutil.Process(pid).create_time()}
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return None


def _is_running(identity: dict[str, float]) -> bool:
    return _identity(int(identity["pid"])) == identity


def _remember(programs: list[Program], state_file: Path) -> None:
    """Write down what is running, for the next start."""
    pids = [program.process.pid for program in programs if program.process is not None]
    state = {
        "runner": _identity(os.getpid()),
        "programs": [identity for pid in pids if (identity := _identity(pid))],
    }
    state_file.write_text(json.dumps(state), encoding="utf-8")


def _already_running(state_file: Path) -> bool:
    """Check for another running copy, and clean up after one that was killed."""
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if _is_running(state["runner"]):
        return True
    for identity in state["programs"]:
        if _is_running(identity):
            pid = int(identity["pid"])
            say("clipforge", f"Stopping a program left over from the last run ({pid})")
            kill_process_tree(pid)
    return False


def _wait_for(address: str, seconds: float) -> bool:
    """Ask an address until it answers. Returns False if it never does."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        with (
            contextlib.suppress(OSError),
            urllib.request.urlopen(address, timeout=2),  # noqa: S310 - our own address
        ):
            return True
        time.sleep(0.5)
    return False


def _announce_when_ready(settings: Settings, open_browser: bool) -> None:
    health = "/api/v1/health"
    page = f"http://127.0.0.1:{settings.web_port}"
    # First the API alone, then again through the web page's address. The second
    # question proves that both halves work together.
    if _wait_for(f"http://127.0.0.1:{settings.api_port}{health}", 60) and _wait_for(
        f"{page}{health}", 60
    ):
        say("clipforge", f"Ready: {page}   (Ctrl+C stops everything)")
        if open_browser:
            webbrowser.open(page)
    else:
        say("clipforge", "The page did not answer within a minute. Look for errors above.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run ClipForge for development.")
    parser.add_argument("--no-browser", action="store_true", help="do not open the page")
    arguments = parser.parse_args()

    if sys.platform == "win32":
        os.system("")  # noqa: S605, S607 - switches on colours in older consoles
    settings = get_settings()
    settings.create_directories()
    state_file = settings.temp_dir / "devserver.json"
    if _already_running(state_file):
        say("clipforge", f"Already running: http://127.0.0.1:{settings.web_port}")
        return 1

    if not (FRONTEND_ROOT / "node_modules").is_dir():
        say("clipforge", "The web packages are missing. Run: .\\clipforge setup")
        return 1
    for port, variable in (
        (settings.api_port, "CLIPFORGE_API_PORT"),
        (settings.web_port, "CLIPFORGE_WEB_PORT"),
    ):
        if not _port_is_free(port):
            say("clipforge", f"Port {port} is used by another program.")
            say("clipforge", f"Close that program, or set {variable} in .env to another number.")
            return 1

    programs = _programs(settings)
    for program in programs:
        program.start()
    _remember(programs, state_file)
    threading.Thread(
        target=_announce_when_ready, args=(settings, not arguments.no_browser), daemon=True
    ).start()

    try:
        while True:
            time.sleep(0.5)
            for program in programs:
                if not program.has_stopped():
                    continue
                if program.stops_too_often():
                    say("clipforge", f"'{program.name}' keeps stopping. Its last message says why.")
                    return 1
                say("clipforge", f"'{program.name}' stopped. Starting it again.")
                program.start()
                _remember(programs, state_file)
    except KeyboardInterrupt:
        say("clipforge", "Stopping. Unfinished jobs continue at the next start.")
    finally:
        # Pressing Ctrl+C twice must not interrupt the clean-up.
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        for program in reversed(programs):
            program.stop()
        state_file.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
