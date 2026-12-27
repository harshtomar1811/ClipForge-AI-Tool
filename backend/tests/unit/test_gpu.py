"""What happens when the graphics card has a problem."""

import sys
import time

import pytest

from clipforge.engines.speech import gpu
from clipforge.engines.speech.gpu import Attempt


def test_the_plan_gets_smaller_and_ends_on_the_processor() -> None:
    plan = gpu.plan_attempts("auto", gpu_works=True, batch_size=8)
    assert [(a.device, a.batch_size) for a in plan] == [
        *(("cuda", 8), ("cuda", 4), ("cuda", 1), ("cpu", 1))
    ]
    assert gpu.plan_attempts("cpu", gpu_works=True, batch_size=8) == [Attempt("cpu", 1)]
    assert gpu.plan_attempts("auto", gpu_works=False, batch_size=8) == [Attempt("cpu", 1)]


@pytest.fixture(autouse=True)
def _no_counter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gpu, "_open_gpu_counter", lambda: None)


def test_full_memory_leads_to_smaller_pieces_and_then_to_the_processor() -> None:
    tried = []

    def work(attempt: Attempt) -> str:
        tried.append(attempt)
        if attempt.device == "cuda":
            raise RuntimeError("CUDA failed with error out of memory")
        return "done"

    plan = gpu.plan_attempts("auto", gpu_works=True, batch_size=2)
    result, outcome = gpu.run_with_fallback(plan, work)
    assert (result, tried, outcome.device) == ("done", plan, "Processor")
    assert outcome.notes == [
        "The graphics card ran out of memory. It was repeated in smaller pieces.",
        "The graphics card ran out of memory. The processor was used instead.",
    ]


def test_a_missing_library_leads_to_the_processor() -> None:
    def work(attempt: Attempt) -> int:
        if attempt.device == "cuda":
            raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
        return 1

    _, outcome = gpu.run_with_fallback([Attempt("cuda", 1), Attempt("cpu", 1)], work)
    assert "could not be used" in outcome.notes[0]


def test_other_errors_are_not_hidden() -> None:
    def work(_: Attempt) -> None:
        raise ValueError("broken file")

    with pytest.raises(ValueError, match="broken file"):
        gpu.run_with_fallback([Attempt("cuda", 1), Attempt("cpu", 1)], work)


def test_the_meter_subtracts_what_was_used_before(monkeypatch: pytest.MonkeyPatch) -> None:
    used = [1000 * gpu.MIB]
    monkeypatch.setattr(gpu, "_open_gpu_counter", lambda: lambda: used[0])
    with gpu.MemoryMeter() as meter:
        used[0] = 3500 * gpu.MIB
        time.sleep(0.25)
        used[0] = 1200 * gpu.MIB
    assert meter.used_mb == 2500


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows needs these files by name")
def test_pytorch_brings_the_files_for_faster_whisper() -> None:
    folder = gpu.cuda_folder()
    assert folder is not None
    if not any(folder.glob("torch_cuda*.dll")):
        pytest.skip("PyTorch is installed without support for graphics cards")
    assert gpu.has_cuda_files()
