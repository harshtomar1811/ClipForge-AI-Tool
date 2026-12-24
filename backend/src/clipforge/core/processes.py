"""Safe helpers for running other programs.

Commands are always lists, never one string, and never go through a shell. A
file name that contains `&` or `;` is then only a strange name, not a command.
"""

import contextlib
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import psutil

# Stops a black console window from flashing up for each command on Windows.
if sys.platform == "win32":
    NO_WINDOW = subprocess.CREATE_NO_WINDOW
else:
    NO_WINDOW = 0


class ProgramNotFoundError(Exception):
    """The program is not installed, or not on PATH."""


@dataclass(frozen=True, slots=True)
class CommandResult:
    exit_code: int
    stdout: str
    stderr: str


def find_program(name_or_path: str) -> Path:
    """Return the full path of a program, or raise ProgramNotFoundError."""
    found = shutil.which(name_or_path)
    if found is None:
        raise ProgramNotFoundError(name_or_path)
    return Path(found)


def run_command(program: str, arguments: Sequence[str], *, timeout: float) -> CommandResult:
    """Run a short command and wait for it.

    Raises ProgramNotFoundError if it is missing, and subprocess.TimeoutExpired
    if it takes too long. The program is stopped in that case.
    """
    completed = subprocess.run(  # noqa: S603 - a list of arguments, no shell
        [str(find_program(program)), *arguments],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        timeout=timeout,
        creationflags=NO_WINDOW,
        check=False,
    )
    return CommandResult(completed.returncode, completed.stdout, completed.stderr)


def kill_process_tree(pid: int, *, timeout: float = 3.0) -> None:
    """Stop a process and everything it started.

    Stopping only the parent would leave its children, such as FFmpeg, running.
    """
    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    processes = [*parent.children(recursive=True), parent]
    for process in processes:
        with contextlib.suppress(psutil.NoSuchProcess, psutil.AccessDenied):
            process.kill()
    psutil.wait_procs(processes, timeout=timeout)
