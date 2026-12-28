"""The commands check-ai, evaluate and models, with tiny models."""

import json
import shutil
import sys
import wave
from pathlib import Path

import pytest

from clipforge.core.config import Settings
from clipforge.db.models import ClipCandidate, HighlightRun, MediaAsset, Project, SourceType
from clipforge.db.session import session_scope
from clipforge.engines.highlights.score import Weights
from clipforge.engines.highlights.types import Criterion
from clipforge.engines.speech.types import (
    Language,
    Segment,
    Span,
    TranscriptFile,
    TranscriptWord,
    Word,
)
from clipforge.services.transcripts import get_transcript, save_transcript
from clipforge.tools import check_ai, check_clips, evaluate, evaluate_clips, models
from clipforge.tools.sample_stories import FOLDER as SAMPLES
from llm.fake_ollama import FakeOllama
from media import make
from speech.mini_models import SENTENCE

TURNS = json.loads((SAMPLES / "two_voices.json").read_text(encoding="utf-8"))


@pytest.fixture
def sound(settings: Settings) -> Path:
    path = settings.data_dir / "two_voices.wav"
    path.parent.mkdir(parents=True, exist_ok=True)
    make.ffmpeg(
        *("-i", str(SAMPLES / "two_voices.ogg"), "-ac", "1", "-ar", "16000"),
        *("-c:a", "pcm_s16le", str(path)),
    )
    return path


@pytest.mark.usefixtures("speech_models")
def test_check_ai_writes_an_honest_report(
    settings: Settings, sound: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = settings.data_dir / check_ai.FOLDER
    folder.mkdir(parents=True)
    with wave.open(str(sound), "rb") as file:
        data = file.readframes(file.getnframes())
    lines = []
    for number, turn in enumerate(TURNS):
        name = f"line-{number}.wav"
        part = data[(turn["start_ms"] - 100) * 32 : (turn["end_ms"] + 100) * 32]
        check_ai._write(folder / name, part)
        words = [{"text": word, "start_ms": 100} for word in turn["text"].split()]
        lines.append({"file": name, "speaker": turn["speaker"], "words": words})
    # Windows PowerShell may write a mark at the start of a text file.
    content = json.dumps({"voices": ["One", "Two"], "lines": lines})
    (folder / "lines.json").write_text(content, encoding="utf-8-sig")

    conversation = check_ai.join_lines(folder)
    assert [turn.speaker for turn in conversation.turns] == [0, 1, 0, 1]
    assert conversation.turns[0].start_ms == pytest.approx(600, abs=60)

    report = tmp_path / "ai-check.md"
    monkeypatch.setattr(check_ai, "REPORT", report)
    monkeypatch.setattr(sys, "argv", ["check-ai", "--quick"])
    # The tiny model understands nothing, and the report must say so.
    assert check_ai.main() == 1
    text = report.read_text(encoding="utf-8")
    assert "Speech to text: wrong words" in text
    assert "Failed" in text
    assert "Not installed. Run .\\clipforge models speakers" in text


@pytest.mark.usefixtures("speech_models", "database")
def test_evaluate_compares_models_on_checked_sentences(
    settings: Settings, sound: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = tmp_path / "speech-models.md"
    monkeypatch.setattr(evaluate, "REPORT", report)
    assert evaluate.main() == 1  # Nothing is checked yet.

    def segment(turn: dict[str, int], text: str) -> Segment:
        span = Span(start_ms=turn["start_ms"], end_ms=turn["end_ms"])
        word = TranscriptWord(**span.model_dump(), text=text, confidence=1)
        return Segment(**span.model_dump(), speaker=0, text=text, confidence=1, words=[word])

    made = TranscriptFile(
        language=Language.ENGLISH,
        duration_ms=24_000,
        speakers=1,
        # The first text is what the tiny model writes. The last one is not checked.
        segments=[segment(TURNS[0], SENTENCE), segment(TURNS[3], "something else")],
        marks=[],
        runs=[],
    )
    with session_scope() as session:
        project = Project(title="Talk", source_type=SourceType.UPLOAD, source_name="x")
        project.assets.append(MediaAsset(kind="audio", path=sound.name, size_bytes=1))
        session.add(project)
        session.flush()
        save_transcript(session, project, made)
        get_transcript(session, project.id).segments[0].is_checked = True

    assert evaluate.main() == 0
    text = report.read_text(encoding="utf-8")
    assert "## English, 7 checked words" in text
    assert "| turbo: Whisper large-v3-turbo | 0.0% |" in text
    assert "| small: Whisper small | 0.0% |" in text
    assert "Check at least 100 words" in text


def test_words_go_to_the_nearest_sentence() -> None:
    from clipforge.engines.speech.types import RunReport, WordsFile

    sentences = [
        (Span(start_ms=0, end_ms=1000), "one two"),
        (Span(start_ms=5000, end_ms=6000), "three four"),
    ]
    sample = evaluate.Sample("Talk", Language.ENGLISH, "x", sentences)
    words = [("one", 100), ("two", 1100), ("free", 4900), ("four", 5500)]
    made = WordsFile(
        language=Language.ENGLISH,
        words=[Word(text=t, start_ms=s, end_ms=s + 100, confidence=1) for t, s in words],
        speech=[],
        duration_ms=6000,
        run=RunReport(model="x", device="x", seconds=1),
    )
    errors = evaluate.score_text(sample, made)
    assert (errors.words, errors.errors) == (4, 1)


def test_the_speaker_model_explains_how_to_get_access(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["models", "speakers"])
    monkeypatch.setattr(shutil, "disk_usage", lambda _: shutil._ntuple_diskusage(10**12, 0, 10**12))
    assert models.main() == 1
    output = capsys.readouterr().out
    assert "accept the conditions" in output
    assert "CLIPFORGE_HUGGINGFACE_TOKEN" in output


def test_a_full_disk_stops_the_download(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["models"])
    monkeypatch.setattr(
        shutil, "disk_usage", lambda _: shutil._ntuple_diskusage(10**12, 0, 12 * 1024**3)
    )
    assert models.main() == 1
    assert "only 12 GB are free" in capsys.readouterr().out


def test_check_clips_writes_a_report_that_can_be_judged(
    settings: Settings,
    ollama: FakeOllama,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report = tmp_path / "clips-check.md"
    monkeypatch.setattr(check_clips, "REPORT", report)
    monkeypatch.setattr(sys, "argv", ["check-clips"])
    check_clips.main()
    text = report.read_text(encoding="utf-8")
    for name in ("English", "Hindi", "Hinglish"):
        assert f"| {name}: good moments among the first" in text
        assert f"## {name}" in text
    assert "Spoken instructions are ignored | average rating" in text
    assert "| Graphics memory is free afterwards | yes | yes | Passed |" in text
    assert "- Headline (model): " in text and "- Headline (speaker): " in text

    # A model that talks nonsense must never pass.
    ollama.behave = lambda *_: "I like all of them!"
    assert check_clips.main() == 1
    assert "Only measured signals were used. | gives usable answers | Failed |" in report.read_text(
        encoding="utf-8"
    )


def test_check_clips_needs_ollama(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["check-clips"])
    assert check_clips.main() == 1
    assert "Ollama is not running" in capsys.readouterr().out


@pytest.mark.usefixtures("database")
def test_evaluate_clips_compares_with_your_stars(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = tmp_path / "clip-suggestions.md"
    monkeypatch.setattr(evaluate_clips, "REPORT", report)
    assert evaluate_clips.main() == 1  # Nothing is marked yet.

    segments = [
        Segment(
            start_ms=n * 10_000,
            end_ms=n * 10_000 + 9_000,
            speaker=0,
            text=f"Sentence {n}.",
            confidence=1,
            words=[
                TranscriptWord(
                    text="Yes.", start_ms=n * 10_000, end_ms=n * 10_000 + 9_000, confidence=1
                )
            ],
        )
        for n in range(30)
    ]
    made = TranscriptFile(
        language=Language.ENGLISH,
        duration_ms=300_000,
        speakers=1,
        segments=segments,
        marks=[],
        runs=[],
    )
    with session_scope() as session:
        project = Project(title="A | B", source_type=SourceType.UPLOAD, source_name="x.mp4")
        session.add(project)
        session.flush()
        transcript = save_transcript(session, project, made)
        session.flush()
        rows = get_transcript(session, project.id).segments
        for index in (2, 3, 4, 10, 11, 20):
            rows[index].is_starred = True
        ids = project.id, transcript.id
    assert evaluate_clips.main() == 1  # There are stars, but no suggestions.

    good = {c.value: 0.9 for c in Criterion}
    bad = {c.value: 0.1 for c in Criterion}
    with session_scope() as session:
        run = HighlightRun(
            **{"project_id": ids[0], "transcript_id": ids[1], "prompt_version": "1"},
            **{"min_ms": 15_000, "max_ms": 90_000, "wanted": 10, "possible": 9},
            weights=Weights().model_dump(),
        )
        for position, (start, end, rating) in enumerate(
            # The first two moments, half of nothing, and one that nobody marked.
            [(20, 49, 5), (105, 125, 4), (190, 206, 3), (250, 280, 2)]
        ):
            run.candidates.append(
                ClipCandidate(
                    **{"position": position, "text": "", "reason": "", "total": 0.0},
                    **{"start_ms": start * 1000, "end_ms": end * 1000},
                    measured=bad if rating > 3 else good,
                    ratings={"hook": {"rating": rating, "quote": "Yes."}},
                )
            )
        session.add(run)
    assert evaluate_clips.main() == 0
    text = report.read_text(encoding="utf-8")
    assert "| A / B | en | 3 | 3 of 4 | 3 of 3 | 3 |" in text
    assert "Not reached yet" in text  # It needs three videos.
    assert "Fewer than 8 moments" in text
