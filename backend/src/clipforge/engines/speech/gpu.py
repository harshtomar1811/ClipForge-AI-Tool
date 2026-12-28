"""Runs AI models on the graphics card, and on the processor when that fails."""

import ctypes
import importlib.util
import logging
import os
import sys
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import TracebackType
from typing import Literal, Self, TypeVar

logger = logging.getLogger(__name__)

Result = TypeVar("Result")
DeviceSetting = Literal["auto", "cpu"]

MIB = 1024**2

# NVIDIA's math libraries. PyTorch brings them along, and faster-whisper needs the
# same ones. The order matters: the second file needs the first.
_CUDA_FILES = ("cublasLt64_12.dll", "cublas64_12.dll")


@dataclass(frozen=True, slots=True)
class Attempt:
    """One way to run a model."""

    device: Literal["cuda", "cpu"]
    batch_size: int

    @property
    def label(self) -> str:
        return "Graphics card" if self.device == "cuda" else "Processor"


@dataclass(slots=True)
class Outcome:
    """How a run went. Becomes a part of the saved report."""

    device: str = ""
    seconds: float = 0.0
    gpu_memory_mb: int | None = None
    notes: list[str] = field(default_factory=list)


def cuda_folder() -> Path | None:
    """The folder with PyTorch's NVIDIA files, found without loading PyTorch."""
    torch = importlib.util.find_spec("torch")
    if torch is None or not torch.submodule_search_locations:
        return None
    return Path(torch.submodule_search_locations[0]) / "lib"


def has_cuda_files() -> bool:
    if sys.platform != "win32":
        return True  # On Linux, PyTorch finds its own files.
    folder = cuda_folder()
    return folder is not None and all((folder / name).is_file() for name in _CUDA_FILES)


def load_cuda_files() -> None:
    """Make PyTorch's NVIDIA files usable for faster-whisper on Windows.

    faster-whisper asks Windows for "cublas64_12.dll" by name only. Windows does not
    look inside Python packages, so the file must already be loaded, or its folder
    must be on the search path. This does both.
    """
    folder = cuda_folder()
    if sys.platform != "win32" or folder is None or not has_cuda_files():
        return
    os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ.get('PATH', '')}"
    os.add_dll_directory(str(folder))
    for name in _CUDA_FILES:
        try:
            ctypes.WinDLL(str(folder / name))
        except OSError:
            # The model then reports the problem itself, and the processor takes over.
            logger.warning("Windows could not load %s", name, exc_info=True)


def plan_attempts(setting: DeviceSetting, *, gpu_works: bool, batch_size: int) -> list[Attempt]:
    """The ways to try, best first. Smaller batches need less memory."""
    attempts = [Attempt("cpu", 1)]
    if setting == "cpu" or not gpu_works:
        return attempts
    sizes = dict.fromkeys((batch_size, max(1, batch_size // 2), 1))
    return [Attempt("cuda", size) for size in sizes] + attempts


def run_with_fallback(
    attempts: Sequence[Attempt], work: Callable[[Attempt], Result]
) -> tuple[Result, Outcome]:
    """Run `work`, and try the next way if the graphics card is the problem.

    Other errors are not hidden. A broken file stays broken on every device.
    """
    outcome = Outcome()
    for index, attempt in enumerate(attempts):
        started = time.monotonic()
        try:
            with MemoryMeter(enabled=attempt.device == "cuda") as meter:
                result = work(attempt)
        except Exception as error:
            note = _explain_gpu_problem(error)
            is_last = index == len(attempts) - 1
            if attempt.device == "cpu" or is_last or note is None:
                raise
            logger.warning("%s", note, extra={"batch_size": attempt.batch_size}, exc_info=True)
            _free_gpu_memory()
            following = attempts[index + 1]
            action = (
                "The processor was used instead."
                if following.device == "cpu"
                else "It was repeated in smaller pieces."
            )
            outcome.notes.append(f"{note} {action}")
            continue
        outcome.device = attempt.label
        outcome.seconds = round(time.monotonic() - started, 1)
        outcome.gpu_memory_mb = meter.used_mb
        return result, outcome
    raise AssertionError("There is always at least one attempt.")


def _explain_gpu_problem(error: Exception) -> str | None:
    """A sentence for problems of the graphics card, None for all other errors."""
    text = str(error).lower()
    if "out of memory" in text:
        return "The graphics card ran out of memory."
    if "cublas" in text or "cudnn" in text or "cuda" in text:
        return "The graphics card could not be used."
    return None


def _free_gpu_memory() -> None:
    import gc

    gc.collect()
    torch = sys.modules.get("torch")
    if torch is not None and torch.cuda.is_available():
        torch.cuda.empty_cache()


class MemoryMeter:
    """Measures how much graphics memory a piece of work needs.

    Windows does not tell how much a single program uses. So this reads the total
    ten times a second, and subtracts what was in use before the work began.
    """

    def __init__(self, *, enabled: bool = True) -> None:
        self._enabled = enabled
        self._read: Callable[[], int] | None = None
        self._before = 0
        self._peak = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def used_mb(self) -> int | None:
        return max(0, self._peak - self._before) // MIB if self._read else None

    def __enter__(self) -> Self:
        if self._enabled:
            self._read = _open_gpu_counter()
        if self._read is not None:
            self._before = self._peak = self._read()
            self._thread = threading.Thread(target=self._watch, daemon=True)
            self._thread.start()
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
            self._sample()

    def _watch(self) -> None:
        while not self._stop.wait(0.1):
            self._sample()

    def _sample(self) -> None:
        if self._read is not None:
            self._peak = max(self._peak, self._read())


def has_graphics_card() -> bool:
    """Is there an NVIDIA card with a working driver? Asked without loading PyTorch."""
    return _open_gpu_counter() is not None


def _open_gpu_counter() -> Callable[[], int] | None:
    """A function that returns the graphics memory in use, in bytes."""
    try:
        import pynvml

        pynvml.nvmlInit()
        gpu = pynvml.nvmlDeviceGetHandleByIndex(0)
        pynvml.nvmlDeviceGetMemoryInfo(gpu)
    except Exception:
        # No NVIDIA card or no driver. Measuring is useful, but never essential.
        logger.info("Graphics memory cannot be measured on this computer")
        return None
    return lambda: int(pynvml.nvmlDeviceGetMemoryInfo(gpu).used)
