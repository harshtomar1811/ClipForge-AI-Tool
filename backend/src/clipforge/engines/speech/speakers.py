"""Finds out who speaks when, using pyannote.audio.

The model does not know names. It turns every piece of voice into a list of
numbers that describes its sound, and groups similar ones. The result is "speaker
1 from 0:00 to 0:14". You give the speakers their names later.
"""

import os
import warnings
from collections.abc import Callable
from pathlib import Path
from typing import Any

from clipforge.engines.speech.gpu import Attempt
from clipforge.engines.speech.types import Turn
from clipforge.engines.speech.voice import SAMPLE_RATE, Sound

OnProgress = Callable[[float], None]

# pyannote's own value is 32. With it, users measured up to 9.5 GB of graphics
# memory on long files. With 4, it stayed below 1 GB.
EMBEDDING_BATCH = 4

# Which part of the time each of the two slow steps takes, roughly.
_SHARES = {"segmentation": (0.0, 0.3), "embeddings": (0.3, 0.7)}


def separate_speakers(
    sound: Sound,
    folder: Path,
    *,
    attempt: Attempt,
    speakers: int | None,
    on_progress: OnProgress,
) -> list[Turn]:
    """Return who speaks when. Turns never overlap, so each word has one speaker."""
    # pyannote would otherwise send usage numbers to its maker.
    os.environ["PYANNOTE_METRICS_ENABLED"] = "0"
    # pyannote's own file reader often fails on Windows. It is not used here: the
    # sound is passed directly.
    warnings.filterwarnings("ignore", message=r"\s*torchcodec is not installed")
    # Very short turns cause this one. It says nothing about the result.
    warnings.filterwarnings("ignore", message=r"std\(\): degrees of freedom")
    import torch
    from pyannote.audio import Pipeline

    pipeline: Any = Pipeline.from_pretrained(folder)
    pipeline.embedding_batch_size = min(EMBEDDING_BATCH, attempt.batch_size)
    pipeline.segmentation_batch_size = attempt.batch_size
    pipeline.to(torch.device(attempt.device))

    def report(
        step: str, _: object, *, completed: int | None = None, total: int | None = None, **__: Any
    ) -> None:
        if step in _SHARES and total:
            begin, share = _SHARES[step]
            on_progress(begin + share * (completed or 0) / total)

    with torch.inference_mode():
        answer = pipeline(
            {"waveform": torch.from_numpy(sound)[None], "sample_rate": SAMPLE_RATE},
            hook=report,
            num_speakers=speakers,
        )
    return number_by_appearance(
        [
            (round(turn.start * 1000), round(turn.end * 1000), str(name))
            for turn, _, name in answer.exclusive_speaker_diarization.itertracks(yield_label=True)
        ]
    )


def number_by_appearance(turns: list[tuple[int, int, str]]) -> list[Turn]:
    """The first voice becomes number 0, the next new voice number 1, and so on."""
    numbers: dict[str, int] = {}
    ordered = []
    for start, end, name in sorted(turns):
        number = numbers.setdefault(name, len(numbers))
        ordered.append(Turn(start_ms=max(0, start), end_ms=end, speaker=number))
    return ordered
