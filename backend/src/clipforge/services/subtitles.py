"""Writes a transcript as a file for other programs."""

import json
import re
from collections.abc import Sequence
from enum import StrEnum

from clipforge.db.models import Transcript, TranscriptSegment, TranscriptWord

# Common rules for subtitles that people can read comfortably.
LONGEST_LINE = 42
MOST_LINES = 2
LONGEST_CUE_MS = 6_000
SHORTEST_CUE_MS = 800
BREAK_MS = 700

_SENTENCE_END = re.compile(r"[.!?…।][\"')\]”’]*$")  # noqa: RUF001


class ExportFormat(StrEnum):
    TXT = "txt"
    JSON = "json"
    SRT = "srt"
    # The same subtitles in the format that web browsers understand.
    VTT = "vtt"


def export_transcript(transcript: Transcript, kind: ExportFormat) -> str:
    match kind:
        case ExportFormat.TXT:
            return _as_text(transcript)
        case ExportFormat.JSON:
            return _as_json(transcript)
        case ExportFormat.SRT:
            return _as_subtitles(transcript.segments)
        case ExportFormat.VTT:
            blocks = _as_subtitles(transcript.segments)
            return "WEBVTT\n\n" + re.sub(r"(\d\d:\d\d:\d\d),(\d{3})", r"\1.\2", blocks)


def _clock(milliseconds: int) -> str:
    minutes, seconds = divmod(milliseconds // 1000, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def _as_text(transcript: Transcript) -> str:
    """Sentences of the same person form one paragraph."""
    paragraphs: list[str] = []
    previous = None
    for segment in transcript.segments:
        if not segment.text:
            continue
        if paragraphs and segment.speaker_id == previous:
            paragraphs[-1] += f" {segment.text}"
            continue
        previous = segment.speaker_id
        name = segment.speaker.label if segment.speaker else "Unknown"
        paragraphs.append(f"[{_clock(segment.start_ms)}] {name}: {segment.text}")
    return "\n\n".join(paragraphs) + "\n"


def _as_json(transcript: Transcript) -> str:
    content = {
        "language": transcript.language,
        "version": transcript.version,
        "duration_ms": transcript.duration_ms,
        "speakers": [speaker.label for speaker in transcript.speakers],
        "segments": [
            {
                "start_ms": segment.start_ms,
                "end_ms": segment.end_ms,
                "speaker": segment.speaker.label if segment.speaker else None,
                "text": segment.text,
                "words": [
                    {
                        "start_ms": word.start_ms,
                        "end_ms": word.end_ms,
                        "text": word.text,
                        "filler": word.filler,
                    }
                    for word in segment.words
                ],
            }
            for segment in transcript.segments
        ],
        "marks": transcript.marks,
    }
    return json.dumps(content, ensure_ascii=False, indent=2) + "\n"


def _as_subtitles(segments: Sequence[TranscriptSegment]) -> str:
    cues = [cue for segment in segments for cue in _split_into_cues(segment.words)]
    blocks = []
    for number, cue in enumerate(cues, start=1):
        start, end = cue[0].start_ms, cue[-1].end_ms
        following = cues[number][0].start_ms if number < len(cues) else None
        # A very short cue would only flash up. It may stay until the next one.
        end = max(end, start + SHORTEST_CUE_MS)
        if following is not None:
            end = max(start + 1, min(end, following))
        text = "\n".join(_wrap([word.text for word in cue]))
        blocks.append(f"{number}\n{_srt_time(start)} --> {_srt_time(end)}\n{text}\n")
    return "\n".join(blocks)


def _split_into_cues(words: Sequence[TranscriptWord]) -> list[list[TranscriptWord]]:
    cues: list[list[TranscriptWord]] = []
    for word in words:
        if cues:
            cue = cues[-1]
            fits = len(_wrap([*(w.text for w in cue), word.text])) <= MOST_LINES
            is_near = word.start_ms - cue[-1].end_ms < BREAK_MS
            is_short = word.end_ms - cue[0].start_ms <= LONGEST_CUE_MS
            if fits and is_near and is_short and not _SENTENCE_END.search(cue[-1].text):
                cue.append(word)
                continue
        cues.append([word])
    return cues


def _wrap(words: Sequence[str]) -> list[str]:
    lines = [""]
    for word in words:
        longer = f"{lines[-1]} {word}".strip()
        if len(longer) <= LONGEST_LINE or not lines[-1]:
            lines[-1] = longer
        else:
            lines.append(word)
    return lines


def _srt_time(milliseconds: int) -> str:
    seconds, rest = divmod(milliseconds, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{rest:03}"
