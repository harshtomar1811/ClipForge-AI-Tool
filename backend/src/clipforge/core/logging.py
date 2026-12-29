"""Structured logging.

Each process writes two versions of every message: a readable line in the
terminal, and one JSON object per line in the data folder. The JSON file can be
searched by field, for example every line with a certain request ID.
"""

import json
import logging
import logging.handlers
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from clipforge.core.config import Settings

# Set by the API for each request and by the workers for each job. Every message
# logged in that context carries the value without passing it around by hand.
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
job_id_var: ContextVar[str | None] = ContextVar("job_id", default=None)

HIDDEN = "[hidden]"
_SECRET_NAMES = re.compile(
    r"token|secret|password|passwd|authorization|api_?key|cookie", re.IGNORECASE
)
_SECRET_TEXT = (
    # Bearer tokens in copied headers.
    (re.compile(r"(?i)\b(bearer)\s+[\w\-.~+/]+=*"), rf"\1 {HIDDEN}"),
    # Access keys of Hugging Face.
    (re.compile(r"\bhf_[0-9A-Za-z]{10,}"), HIDDEN),
    # user:password@host inside a connection address.
    (re.compile(r"(\w+://[^\s:/@]+):[^\s@/]+@"), rf"\1:{HIDDEN}@"),
    # The same with "OAuth", which Instagram wants for uploads.
    (re.compile(r"\b(OAuth)\s+[\w\-.~+/|]{16,}=*"), rf"\1 {HIDDEN}"),
    # code=..., client_secret=... in a web address or a form.
    (
        re.compile(r"(?i)\b(\w*(?:token|code|secret|password|verifier|signature|state))=[^\s&]+"),
        rf"\1={HIDDEN}",
    ),
)

_STANDARD_FIELDS = frozenset(logging.makeLogRecord({}).__dict__) | {"message", "asctime"}


def redact(value: Any, name: str = "") -> Any:
    """Hide secrets by field name and by pattern, including inside nested data."""
    if name and _SECRET_NAMES.search(name):
        return HIDDEN
    if isinstance(value, str):
        for pattern, replacement in _SECRET_TEXT:
            value = pattern.sub(replacement, value)
        return value
    if isinstance(value, dict):
        return {key: redact(item, str(key)) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [redact(item) for item in value]
    return value


def _extra_fields(record: logging.LogRecord) -> dict[str, Any]:
    fields = {
        key: redact(value, key)
        for key, value in record.__dict__.items()
        if key not in _STANDARD_FIELDS and not key.startswith("_")
    }
    for name, variable in (("request_id", request_id_var), ("job_id", job_id_var)):
        if (current := variable.get()) and name not in fields:
            fields[name] = current
    return fields


class JsonFormatter(logging.Formatter):
    """One JSON object per line."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": redact(record.getMessage()),
            **_extra_fields(record),
        }
        if record.exc_info:
            entry["exception"] = redact(self.formatException(record.exc_info))
        return json.dumps(entry, ensure_ascii=False, default=str)


class ConsoleFormatter(logging.Formatter):
    """A short line for people."""

    def format(self, record: logging.LogRecord) -> str:
        time = datetime.fromtimestamp(record.created).strftime("%H:%M:%S")
        line = f"{time} {record.levelname:<7} {redact(record.getMessage())}"
        if fields := _extra_fields(record):
            line += "  " + " ".join(f"{key}={value}" for key, value in fields.items())
        if record.exc_info:
            line += "\n" + str(redact(self.formatException(record.exc_info)))
        return line


def configure_child_logging(settings: Settings) -> None:
    """Set up logging in a stage's child process.

    A child writes JSON lines to standard error and nothing else. The worker
    reads them and passes them to its own log with `relay_child_line`.
    """
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(settings.log_level)


def relay_child_line(logger: logging.Logger, line: str) -> None:
    """Write one line from a child process into this process's log."""
    try:
        entry = json.loads(line)
        level = logging.getLevelNamesMapping()[entry.pop("level")]
        message = str(entry.pop("message"))
    except (ValueError, KeyError, TypeError, AttributeError):
        # Plain text, for example a warning printed by a library.
        logger.info("Stage output: %s", line)
        return
    entry.pop("time", None)
    if exception := entry.pop("exception", None):
        message = f"{message}\n{exception}"
    logger.log(
        level, "%s", message, extra={k: v for k, v in entry.items() if k not in _STANDARD_FIELDS}
    )


def configure_logging(settings: Settings, process_name: str) -> None:
    """Set up logging for this process.

    Each process gets its own file. On Windows two processes cannot safely
    rotate the same log file.
    """
    settings.log_dir.mkdir(parents=True, exist_ok=True)

    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(ConsoleFormatter())
    file = logging.handlers.RotatingFileHandler(
        settings.log_dir / f"{process_name}.jsonl",
        maxBytes=5_000_000,
        backupCount=3,
        encoding="utf-8",
        delay=True,
    )
    file.setFormatter(JsonFormatter())

    root = logging.getLogger()
    root.handlers[:] = [console, file]
    root.setLevel(settings.log_level)

    # Uvicorn installs its own handlers. Send its messages through ours, and drop
    # its access log because the request middleware already writes a better one.
    for name in ("uvicorn", "uvicorn.error"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    logging.getLogger("uvicorn.access").disabled = True
    # These repeat what our own messages already say.
    # `urllib3` would write down the addresses of platforms, `keyring` says nothing useful.
    for name in ("watchfiles", "celery.worker.strategy", "celery.app.trace", "urllib3", "keyring"):
        logging.getLogger(name).setLevel(logging.WARNING)
