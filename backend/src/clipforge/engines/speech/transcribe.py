"""Turns speech into words with times, using faster-whisper."""

import logging
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

from clipforge.engines.speech.gpu import Attempt
from clipforge.engines.speech.invented import is_doubtful, remove_loops
from clipforge.engines.speech.types import Language, Span, Word
from clipforge.engines.speech.voice import Sound, cut

if TYPE_CHECKING:
    from faster_whisper import WhisperModel

logger = logging.getLogger(__name__)

OnProgress = Callable[[float], None]

# Punctuation that belongs to the word before it. The last two are Hindi.
CLOSING_MARKS = "\"'.。,，!！?？:：”)]}、।॥"  # noqa: RUF001 - these are different characters

# The voice detector marks starts within about 0.03 seconds. Whisper's own word
# times can begin too early after a pause.
LARGEST_CORRECTION_MS = 1_000


@contextmanager
def open_model(folder: Path, attempt: Attempt) -> Iterator["WhisperModel"]:
    """Load a model, and give its memory back afterwards."""
    from faster_whisper import WhisperModel

    model = WhisperModel(
        str(folder),
        device=attempt.device,
        # 8 bits for each number: less than half the memory, almost the same quality.
        compute_type="int8_float16" if attempt.device == "cuda" else "int8",
        local_files_only=True,
    )
    try:
        yield model
    finally:
        model.model.unload_model()


def transcribe(
    model: "WhisperModel",
    sound: Sound,
    clips: Sequence[Span],
    *,
    language: str,
    batch_size: int,
    on_progress: OnProgress,
) -> list[Word]:
    """Write down every clip. Several clips run through the model at once."""
    from faster_whisper import BatchedInferencePipeline

    pipeline = BatchedInferencePipeline(model)
    words: list[Word] = []
    for first in range(0, len(clips), batch_size):
        batch = clips[first : first + batch_size]
        answers, _ = pipeline.transcribe(
            sound,
            language=language,
            clip_timestamps=[
                {"start": clip.start_ms / 1000, "end": clip.end_ms / 1000} for clip in batch
            ],
            vad_filter=False,
            word_timestamps=True,
            append_punctuations=CLOSING_MARKS,
            batch_size=len(batch),
        )
        by_clip: dict[int, list[Any]] = defaultdict(list)
        for answer in answers:
            by_clip[_find_clip(batch, answer.seek)].append(answer)
        for index, clip in enumerate(batch):
            found = by_clip[index]
            if any(is_doubtful(answer) for answer in found):
                found = _second_try(model, sound, clip, language)
            words += _read_words(found, clip)
        on_progress(min(1.0, (first + len(batch)) / len(clips)))
    return remove_loops(words)


def _find_clip(batch: Sequence[Span], seek: int) -> int:
    """Which clip an answer belongs to.

    `seek` is where that clip began, in steps of 10 ms and rounded down. The time of
    the answer itself is no help: rounded down, it can lie in the clip before.
    """
    distances = [abs(clip.start_ms - seek * 10) for clip in batch]
    return distances.index(min(distances))


def _second_try(model: "WhisperModel", sound: Sound, clip: Span, language: str) -> list[Any]:
    """Listen again, more carefully. Returns nothing if the text stays doubtful.

    The fast way always takes the most likely words. When it got stuck, less likely
    words are tried step by step, which is what the higher temperatures mean.
    """
    logger.info("Listening to a clip again", extra={"start_ms": clip.start_ms})
    answers, _ = model.transcribe(
        cut(sound, clip),
        language=language,
        temperature=[0.0, 0.2, 0.4, 0.6, 0.8],
        condition_on_previous_text=False,
        word_timestamps=True,
        append_punctuations=CLOSING_MARKS,
    )
    offset = clip.start_ms / 1000
    kept = []
    for answer in answers:
        if is_doubtful(answer):
            continue
        for word in answer.words or []:
            word.start += offset
            word.end += offset
        kept.append(answer)
    return kept


def _read_words(answers: Sequence[Any], clip: Span) -> list[Word]:
    words: list[Word] = []
    earliest = clip.start_ms
    for answer in answers:
        for word in answer.words or []:
            text = word.word.strip()
            if not text:
                continue
            # Times must move forward and stay inside the clip.
            start = min(max(round(word.start * 1000), earliest), clip.end_ms)
            end = min(max(round(word.end * 1000), start), clip.end_ms)
            words.append(
                Word(
                    text=text,
                    start_ms=start,
                    end_ms=end,
                    confidence=round(float(word.probability), 3),
                )
            )
            earliest = end
    return words


def fit_to_speech(words: Sequence[Word], speech: Sequence[Span]) -> list[Word]:
    """Correct word times with the more exact times of the voice detector.

    A word that begins or ends in a silence is moved to the edge of the speech that
    it touches. A word without any speech was invented, and is dropped.
    """
    fitted = []
    position = 0
    for word in words:
        while position < len(speech) and speech[position].end_ms <= word.start_ms:
            position += 1
        touching = []
        for piece in speech[position:]:
            if piece.start_ms >= max(word.end_ms, word.start_ms + 1):
                break
            touching.append(piece)
        if touching:
            best = max(touching, key=lambda piece: piece.overlap_ms(word.start_ms, word.end_ms))
            start = max(word.start_ms, min(best.start_ms, word.end_ms))
            end = min(word.end_ms, max(best.end_ms, start))
            fitted.append(word.model_copy(update={"start_ms": start, "end_ms": end}))
            continue
        near = speech[max(0, position - 1) : position + 1]
        if any(
            piece.overlap_ms(
                word.start_ms - LARGEST_CORRECTION_MS, word.end_ms + LARGEST_CORRECTION_MS
            )
            for piece in near
        ):
            fitted.append(word)  # Very short sounds are easy to miss.
    return fitted


def move_borders(words: Sequence[Word], later_ms: int) -> list[Word]:
    """Correct a model that always changes to the next word a little too early.

    Only borders between two words without a pause are moved. Beside a pause, the
    voice detector already knows the time.
    """
    moved = list(words)
    for index in range(1, len(words)):
        border = words[index].start_ms
        if later_ms == 0 or words[index - 1].end_ms != border:
            continue
        # A very short word keeps at least half of its length.
        border = min(border + later_ms, (border + words[index].end_ms) // 2)
        moved[index - 1] = moved[index - 1].model_copy(update={"end_ms": border})
        moved[index] = moved[index].model_copy(update={"start_ms": border})
    return moved


def detect_language(
    model: "WhisperModel", sound: Sound, clips: Sequence[Span]
) -> tuple[Language, dict[str, float]]:
    """Decide between English and Hindi from up to eight clips across the video.

    Whisper often takes spoken Hindi for Urdu, because the two sound alike. Both
    count as Hindi here.
    """
    step = max(1, len(clips) // 8)
    votes = {"en": 0.0, "hi": 0.0}
    for clip in clips[::step][:8]:
        _, _, scores = model.detect_language(cut(sound, clip))
        found = dict(scores)
        english, hindi = found.get("en", 0.0), found.get("hi", 0.0) + found.get("ur", 0.0)
        total = english + hindi
        if total > 0:
            votes["en"] += english / total * clip.length_ms
            votes["hi"] += hindi / total * clip.length_ms
    total = sum(votes.values()) or 1.0
    shares = {language: round(vote / total, 3) for language, vote in votes.items()}
    return (Language.HINDI if shares["hi"] > shares["en"] else Language.ENGLISH), shares
