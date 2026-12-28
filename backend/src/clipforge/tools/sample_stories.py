"""Three invented conversations with planted good moments, for tests and `check-clips`."""

from dataclasses import dataclass
from pathlib import Path

from clipforge.engines.highlights.types import Sentence, Story
from clipforge.engines.speech.assemble import ends_sentence
from clipforge.engines.speech.types import Language, Span

FOLDER = Path(__file__).parent / "samples"

# People say about three words in a second.
WORD_MS = 330
PAUSE_MS, LONG_PAUSE_MS = 350, 1_200


@dataclass(frozen=True, slots=True)
class Sample:
    story: Story
    # The planted moments.
    moments: list[Span]


def load_sample(language: Language) -> Sample:
    """Read one conversation and give every sentence a time."""
    rows: list[tuple[str, int, int, int]] = []
    marked: list[bool] = []
    time, pause = 500, 0
    for line in (FOLDER / f"{language.value}.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            continue
        if not line:
            pause = LONG_PAUSE_MS
            continue
        speaker, text = line.lstrip("*").split(": ", 1)
        time += pause
        length = len(text.split()) * WORD_MS
        rows.append((text, ord(speaker) - ord("A"), time, time + length))
        marked.append(line.startswith("*"))
        time, pause = time + length, PAUSE_MS

    duration = time + LONG_PAUSE_MS
    sentences = [
        Sentence(
            text=text,
            speaker=speaker,
            start_ms=start,
            end_ms=end,
            confidence=0.95,
            is_end=ends_sentence(text) or index + 1 == len(rows),
            before_ms=rows[index - 1][3] if index else 0,
            after_ms=rows[index + 1][2] if index + 1 < len(rows) else duration,
        )
        for index, (text, speaker, start, end) in enumerate(rows)
    ]
    return Sample(
        story=Story(language=language, duration_ms=duration, sentences=sentences),
        moments=join_marked(sentences, marked),
    )


def join_marked(sentences: list[Sentence], marked: list[bool]) -> list[Span]:
    """Marked sentences in a row form one moment."""
    moments: list[Span] = []
    previous = False
    for sentence, is_marked in zip(sentences, marked, strict=True):
        if is_marked and previous:
            moments[-1] = Span(start_ms=moments[-1].start_ms, end_ms=sentence.end_ms)
        elif is_marked:
            moments.append(Span(start_ms=sentence.start_ms, end_ms=sentence.end_ms))
        previous = is_marked
    return moments
