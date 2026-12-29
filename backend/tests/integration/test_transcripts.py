"""Transcripts from the upload to the export, with real child processes."""

import json
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from clipforge.core.config import Settings
from clipforge.db.models import (
    Job,
    Project,
    SourceType,
    Speaker,
    Transcript,
    TranscriptSegment,
    TranscriptWord,
)
from clipforge.db.session import session_scope
from clipforge.engines.speech.types import (
    Language,
    Mark,
    MarkKind,
    RunReport,
    Segment,
    TranscriptFile,
)
from clipforge.engines.speech.types import TranscriptWord as Word
from clipforge.jobs import dispatch as dispatch_module
from clipforge.jobs.supervisor import Supervisor
from clipforge.services.transcripts import save_transcript
from speech.mini_models import SENTENCE

Sample = Callable[[str], Path]


@pytest.fixture(autouse=True)
def sent(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    messages: list[uuid.UUID] = []
    monkeypatch.setattr(dispatch_module, "dispatch", lambda job_id, _: messages.append(job_id))
    return messages


@pytest.fixture
def work(settings: Settings, sent: list[uuid.UUID]) -> Callable[[], int]:
    def _work() -> int:
        done = 0
        while sent:
            Supervisor(settings).run(sent.pop(0))
            done += 1
        return done

    return _work


def _upload(client: TestClient, sample: Sample, **query: Any) -> dict[str, Any]:
    response = client.post(
        "/api/v1/projects/upload",
        params={"file_name": "talk.mp4", **query},
        content=sample("two_voices.mp4").read_bytes(),
    )
    assert response.status_code == 201, response.text
    project: dict[str, Any] = response.json()
    return project


def _steps(project: dict[str, Any]) -> dict[str, str | None]:
    return {step["stage"]: step["status"] for step in project["steps"]}


@pytest.mark.usefixtures("speech_models")
def test_an_upload_becomes_a_transcript(
    client: TestClient, sample: Sample, work: Callable[[], int]
) -> None:
    project = _upload(client, sample, language="en")
    address = f"/api/v1/projects/{project['id']}"
    assert _steps(project)["transcribe"] is None  # It waits for the sound.
    # The speaker model is not installed, so its step does not appear.
    assert "speakers" not in _steps(project)
    assert client.get(f"{address}/transcript").status_code == 404

    assert work() == 6
    project = client.get(address).json()
    assert (project["status"], project["error_message"]) == ("ready", None)
    assert project["has_transcript"] is True

    transcript = client.get(f"{address}/transcript").json()
    assert (transcript["version"], transcript["language"]) == (1, "en")
    assert [speaker["label"] for speaker in transcript["speakers"]] == ["Speaker A"]
    assert " ".join(s["text"] for s in transcript["segments"]) == f"{SENTENCE} {SENTENCE}"
    assert transcript["runs"][0]["model"] == "Whisper small (1234567)"
    assert transcript["accuracy"]["word_error_rate"] is None

    # Nothing changed, so nothing is done again.
    again = client.post(f"{address}/transcribe", json={"language": "en"})
    assert (again.status_code, work()) == (202, 0)


@pytest.mark.usefixtures("speech_models")
def test_clips_are_searched_as_soon_as_the_transcript_is_ready(
    client: TestClient, sample: Sample, work: Callable[[], int]
) -> None:
    wish = {"min_seconds": 5, "max_seconds": 30, "wanted": 3}
    refused = client.post(
        "/api/v1/projects/upload",
        params={"file_name": "talk.mp4", "find_clips": '{"min_seconds": 1}'},
        content=b"x",
    )
    assert (refused.status_code, "wish for clips" in refused.text) == (400, True)

    project = _upload(client, sample, language="en", find_clips=json.dumps(wish))
    address = f"/api/v1/projects/{project['id']}"
    assert work() == 7
    project = client.get(address).json()
    assert (project["status"], project["error_message"]) == ("ready", None)
    run = client.get(f"{address}/candidates").json()["run"]
    assert (run["min_ms"], run["max_ms"], run["wanted"]) == (5_000, 30_000, 3)

    # Only once: another transcript does not start a search by surprise.
    client.post(f"{address}/transcribe", json={"language": "hinglish"})
    work()
    jobs = client.get(address).json()["jobs"]
    assert [job["stage"] for job in jobs].count("highlights") == 1


@pytest.mark.usefixtures("speech_models")
def test_another_language_makes_a_new_version_and_keeps_the_old_one(
    client: TestClient, sample: Sample, work: Callable[[], int], sent: list[uuid.UUID]
) -> None:
    project = _upload(client, sample, language="en")
    address = f"/api/v1/projects/{project['id']}"
    work()
    client.post(f"{address}/transcribe", json={"language": "hinglish"})
    running = client.post(f"{address}/transcribe", json={"language": "hi"})
    assert running.status_code == 409  # One after the other.
    assert work() == 2  # Only the words and the transcript. The sound is still good.

    newest = client.get(f"{address}/transcript").json()
    assert (newest["version"], newest["versions"]) == (2, [2, 1])
    assert newest["language"] == "hinglish"
    first = client.get(f"{address}/transcript", params={"version": 1}).json()
    assert first["language"] == "en"

    # Back to English: its words were replaced, so they are made again.
    client.post(f"{address}/transcribe", json={"language": "en"})
    assert work() == 2
    assert client.get(f"{address}/transcript").json()["versions"] == [3, 2, 1]
    assert _steps(client.get(address).json())["transcribe"] == "completed"


@pytest.mark.usefixtures("speech_models")
def test_make_again_replaces_words_from_an_older_clipforge(
    client: TestClient, sample: Sample, work: Callable[[], int]
) -> None:
    project = _upload(client, sample, language="en")
    address = f"/api/v1/projects/{project['id']}"
    work()
    with session_scope() as session:
        job = session.scalars(select(Job).where(Job.stage == "transcribe")).one()
        job.params = {**job.params, "recipe": job.params["recipe"] - 1}
    # The same choices as before, but the words were made in an old way.
    client.post(f"{address}/transcribe", json={"language": "en"})
    assert work() == 2
    assert client.get(f"{address}/transcript").json()["versions"] == [2, 1]


@pytest.mark.usefixtures("speaker_model")
def test_the_number_of_speakers_changes_only_what_depends_on_it(
    client: TestClient, sample: Sample, work: Callable[[], int]
) -> None:
    project = _upload(client, sample, language="en", speaker_count=1)
    address = f"/api/v1/projects/{project['id']}"
    assert "speakers" not in _steps(project)  # One person needs no separation.
    work()
    changed = client.post(f"{address}/transcribe", json={"language": "en"}).json()
    assert _steps(changed)["speakers"] == "pending"
    assert _steps(changed)["transcribe"] == "completed"
    assert _steps(changed)["transcript"] is None
    assert work() == 2
    transcript = client.get(f"{address}/transcript").json()
    assert transcript["version"] == 2
    assert transcript["runs"][1]["model"] == "pyannote Community-1 (1234567)"


def test_without_a_model_the_page_says_what_to_do(
    client: TestClient, sample: Sample, work: Callable[[], int], speech_models: Path
) -> None:
    for name in ("turbo", "small"):
        (speech_models / name / "model.json").unlink()
    options = client.get("/api/v1/projects/source-options").json()["speech"]
    assert options == {
        "languages": ["hi", "hinglish"],
        "can_detect_language": False,
        "can_separate_speakers": False,
    }
    project = _upload(client, sample)
    work()
    broken = client.get(f"/api/v1/projects/{project['id']}").json()
    assert broken["status"] == "failed"
    assert ".\\clipforge models turbo" in broken["error_message"]
    assert broken["preview_id"] is not None  # The rest works.

    # The other choice works, and the old failure disappears.
    client.post(f"/api/v1/projects/{project['id']}/transcribe", json={"language": "hi"})
    work()
    assert client.get(f"/api/v1/projects/{project['id']}").json()["status"] == "ready"


# From here on, a transcript is stored directly. No models are needed.


def _segment(speaker: int, start: int, text: str) -> Segment:
    words = [
        Word(text=t, start_ms=start + i * 200, end_ms=start + i * 200 + 150, confidence=0.9)
        for i, t in enumerate(text.split())
    ]
    return Segment(
        speaker=speaker,
        start_ms=start,
        end_ms=words[-1].end_ms,
        text=text,
        confidence=0.9,
        words=words,
    )


@pytest.fixture
def stored(client: TestClient) -> str:
    """The address of a project with a small transcript."""
    made = TranscriptFile(
        language=Language.HINGLISH,
        duration_ms=10_000,
        speakers=2,
        segments=[
            _segment(0, 0, "Aaj hum bat karenge AI ke bare mein."),
            _segment(1, 3000, "Matlab yeh bahut easy hai."),
        ],
        marks=[Mark(kind=MarkKind.SILENCE, start_ms=1800, end_ms=3000)],
        runs=[RunReport(model="Test", device="Processor", seconds=1)],
    )
    with session_scope() as session:
        project = Project(
            title='Interview: "AI" मेरा', source_type=SourceType.UPLOAD, source_name="talk.mp4"
        )
        session.add(project)
        session.flush()
        save_transcript(session, project, made)
        return f"/api/v1/projects/{project.id}"


def test_a_correction_survives_and_reaches_every_export(client: TestClient, stored: str) -> None:
    before = client.get(f"{stored}/transcript").json()
    segment, speaker = before["segments"][0], before["speakers"][0]
    text = "Aaj hum baat karenge AI ke baare mein."
    changed = client.patch(f"/api/v1/transcript/segments/{segment['id']}", json={"text": text})
    assert changed.status_code == 200
    assert client.patch(f"/api/v1/speakers/{speaker['id']}", json={"name": " Harsh "}).json()[
        "label"
    ] == ("Harsh")

    after = client.get(f"{stored}/transcript").json()["segments"][0]
    assert (after["text"], after["original_text"]) == (text, segment["text"])
    assert after["is_checked"] is True
    # Unchanged words keep their times. New ones fit in between.
    assert after["words"][1] == segment["words"][1]
    assert after["words"][3] == segment["words"][3]
    new_word = after["words"][2]
    assert (new_word["text"], new_word["confidence"]) == ("baat", None)
    assert segment["words"][1]["end_ms"] <= new_word["start_ms"] < new_word["end_ms"]
    assert new_word["end_ms"] <= segment["words"][3]["start_ms"]

    for kind in ("txt", "json", "srt"):
        export = client.get(f"{stored}/transcript/export", params={"format": kind})
        assert export.status_code == 200
        assert "baat karenge" in export.text
        assert "bat karenge" not in export.text
        assert f".{kind}" in export.headers["content-disposition"]
        assert "Harsh" in export.text or kind == "srt"


def test_accuracy_counts_only_what_you_checked(client: TestClient, stored: str) -> None:
    first, second = client.get(f"{stored}/transcript").json()["segments"]
    address = "/api/v1/transcript/segments"
    changed = client.patch(
        f"{address}/{first['id']}", json={"text": "Aaj hum baat karenge AI ke baare mein."}
    ).json()
    assert changed["accuracy"] == {
        "checked_segments": 1,
        "checked_words": 8,
        "wrong_words": 2,
        "word_error_rate": 0.25,
    }
    # Marked as right without a change: more words, no more errors.
    changed = client.patch(f"{address}/{second['id']}", json={"is_checked": True}).json()
    assert changed["accuracy"]["checked_words"] == 13
    assert changed["accuracy"]["wrong_words"] == 2


def test_a_sentence_can_change_its_speaker(client: TestClient, stored: str) -> None:
    transcript = client.get(f"{stored}/transcript").json()
    segment, other = transcript["segments"][0], transcript["speakers"][1]
    address = f"/api/v1/transcript/segments/{segment['id']}"
    changed = client.patch(address, json={"speaker_id": other["id"]}).json()
    assert changed["segment"]["speaker_id"] == other["id"]
    assert changed["segment"]["is_checked"] is False
    assert client.patch(address, json={"speaker_id": str(uuid.uuid4())}).status_code == 404
    assert client.patch(address, json={}).status_code == 422


def test_a_sentence_can_become_empty(client: TestClient, stored: str) -> None:
    """For text that the model invented."""
    segment = client.get(f"{stored}/transcript").json()["segments"][1]
    client.patch(f"/api/v1/transcript/segments/{segment['id']}", json={"text": "  "})
    subtitles = client.get(f"{stored}/transcript/export", params={"format": "srt"}).text
    assert "easy" not in subtitles
    exported = client.get(f"{stored}/transcript/export", params={"format": "json"}).json()
    assert exported["segments"][1]["words"] == []


def test_deleting_the_project_deletes_every_word(client: TestClient, stored: str) -> None:
    assert client.delete(stored).status_code == 204
    with session_scope() as session:
        for table in (Transcript, Speaker, TranscriptSegment, TranscriptWord):
            assert session.scalar(select(func.count()).select_from(table)) == 0


def test_an_hour_of_speech_is_saved_and_read_quickly(client: TestClient) -> None:
    import time

    made = TranscriptFile(
        language=Language.ENGLISH,
        duration_ms=3_600_000,
        speakers=2,
        segments=[
            _segment(i % 2, i * 3600, "one two three four five six seven eight nine.")
            for i in range(1000)
        ],
        marks=[],
        runs=[],
    )
    with session_scope() as session:
        project = Project(title="Long", source_type=SourceType.UPLOAD, source_name="x.mp4")
        session.add(project)
        session.flush()
        started = time.monotonic()
        save_transcript(session, project, made)
        saving = time.monotonic() - started
        address = f"/api/v1/projects/{project.id}/transcript"
    started = time.monotonic()
    response = client.get(address)
    reading = time.monotonic() - started
    assert len(json.loads(response.text)["segments"]) == 1000
    # Generous limits. On a normal laptop, both take well under a second.
    assert saving < 3
    assert reading < 5
