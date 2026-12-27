import json
import re
import uuid

import pytest

from clipforge.db.models import Speaker, Transcript, TranscriptSegment, TranscriptWord
from clipforge.services.subtitles import LONGEST_CUE_MS, LONGEST_LINE, export_transcript
from clipforge.services.subtitles import ExportFormat as Format


@pytest.fixture
def transcript() -> Transcript:
    anna = Speaker(id=uuid.uuid4(), position=0, name="Anna")
    other = Speaker(id=uuid.uuid4(), position=1)
    made = Transcript(version=2, language="en", duration_ms=70_000, marks=[], runs=[])
    made.speakers = [anna, other]
    start = 59_000
    for index, (speaker, text) in enumerate(
        [
            (anna, "Welcome to the show."),
            (anna, "This sentence is long enough that nobody could read it on a single line of a "
             "small screen while also looking at the picture behind it."),
            (other, "धन्यवाद।"),
        ]
    ):  # fmt: skip
        segment = TranscriptSegment(
            position=index, speaker=speaker, speaker_id=speaker.id, text=text, start_ms=start
        )
        for position, word in enumerate(text.split()):
            segment.words.append(
                TranscriptWord(position=position, text=word, start_ms=start, end_ms=start + 250)
            )
            start += 280
        segment.end_ms = start - 30
        start += 200
        made.segments.append(segment)
    return made


def test_text_joins_sentences_of_the_same_person(transcript: Transcript) -> None:
    paragraphs = export_transcript(transcript, Format.TXT).split("\n\n")
    assert len(paragraphs) == 2
    assert paragraphs[0].startswith("[0:59] Anna: Welcome to the show. This sentence")
    assert paragraphs[1] == "[1:07] Speaker B: धन्यवाद।\n"


def test_subtitles_follow_the_rules_of_the_format(transcript: Transcript) -> None:
    blocks = export_transcript(transcript, Format.SRT).strip().split("\n\n")
    previous_end = 0
    for number, block in enumerate(blocks, start=1):
        first, times, *lines = block.split("\n")
        assert first == str(number)
        match = re.fullmatch(
            r"(\d\d):(\d\d):(\d\d),(\d{3}) --> (\d\d):(\d\d):(\d\d),(\d{3})", times
        )
        assert match
        h, m, s, ms, h2, m2, s2, ms2 = map(int, match.groups())
        start, end = ((h * 60 + m) * 60 + s) * 1000 + ms, ((h2 * 60 + m2) * 60 + s2) * 1000 + ms2
        assert previous_end <= start < end <= start + LONGEST_CUE_MS
        assert 1 <= len(lines) <= 2
        assert all(len(line) <= LONGEST_LINE for line in lines)
        previous_end = end
    assert blocks[0] == "1\n00:00:59,000 --> 00:01:00,090\nWelcome to the show."
    text = " ".join(" ".join(block.split("\n")[2:]) for block in blocks)
    assert text == " ".join(segment.text for segment in transcript.segments)


def test_json_is_complete(transcript: Transcript) -> None:
    content = json.loads(export_transcript(transcript, Format.JSON))
    assert content["speakers"] == ["Anna", "Speaker B"]
    assert content["segments"][2]["words"][0]["text"] == "धन्यवाद।"


def test_browsers_get_their_own_format(transcript: Transcript) -> None:
    lines = export_transcript(transcript, Format.VTT).split("\n")
    assert lines[:4] == ["WEBVTT", "", "1", "00:00:59.000 --> 00:01:00.090"]
