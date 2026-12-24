import subprocess
import sys
import time

import psutil
import pytest

from clipforge.core.processes import ProgramNotFoundError, kill_process_tree, run_command


def test_output_and_exit_code_are_returned() -> None:
    result = run_command(sys.executable, ["-c", "print('hello'); raise SystemExit(3)"], timeout=20)
    assert (result.exit_code, result.stdout.strip()) == (3, "hello")


def test_special_characters_are_only_text() -> None:
    dangerous = 'clip & echo hacked; "quoted" $(whoami) %PATH%'
    result = run_command(
        sys.executable, ["-c", "import sys; print(sys.argv[1])", dangerous], timeout=20
    )
    assert result.stdout.strip() == dangerous


def test_a_missing_program_has_its_own_error() -> None:
    with pytest.raises(ProgramNotFoundError):
        run_command("clipforge-no-such-program", [], timeout=1)


def test_killing_a_process_also_kills_its_children() -> None:
    code = (
        "import subprocess, sys, time;"
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']);"
        "print(p.pid, flush=True); time.sleep(60)"
    )
    parent = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    assert parent.stdout is not None
    child_pid = int(parent.stdout.readline())

    kill_process_tree(parent.pid)
    parent.wait(timeout=5)

    end = time.monotonic() + 5
    while psutil.pid_exists(child_pid) and time.monotonic() < end:
        time.sleep(0.05)
    assert not psutil.pid_exists(child_pid)


def test_killing_a_finished_process_is_harmless() -> None:
    process = subprocess.Popen([sys.executable, "-c", ""])
    process.wait(timeout=20)
    kill_process_tree(process.pid)
