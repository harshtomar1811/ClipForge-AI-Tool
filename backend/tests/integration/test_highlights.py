"""The search for clips: with a stand-in for Ollama, and with real child processes."""

import io
import itertools
import json
import sys
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from clipforge.core.config import Settings, get_settings
from clipforge.db.models import (
    Clip,
    ClipCandidate,
    HighlightRun,
    Job,
    Project,
    SourceType,
    TranscriptSegment,
)
from clipforge.db.session import session_scope
from clipforge.engines.highlights.score import MOST_OVERLAP
from clipforge.engines.highlights.types import HighlightsFile, Story
from clipforge.engines.llm.ollama import Ollama
from clipforge.engines.speech.types import (
    Language,
    Segment,
    TranscriptFile,
    TranscriptWord,
)
from clipforge.jobs import dispatch as dispatch_module
from clipforge.jobs.child import ChildContext
from clipforge.jobs.stages import highlights as stage
from clipforge.jobs.supervisor import Supervisor
from clipforge.services.transcripts import save_transcript
from clipforge.tools import models
from clipforge.tools.sample_stories import load_sample
from llm.fake_ollama import FakeOllama, sensible

Work = Callable[[], int]


@pytest.fixture(autouse=True)
def sent(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    messages: list[uuid.UUID] = []
    monkeypatch.setattr(dispatch_module, "dispatch", lambda job_id, _: messages.append(job_id))
    return messages


@pytest.fixture
def work(settings: Settings, sent: list[uuid.UUID]) -> Work:
    def _work() -> int:
        done = 0
        while sent:
            # Asked again, because the address of the stand-in is set later.
            Supervisor(get_settings()).run(sent.pop(0))
            done += 1
        return done

    return _work


def _as_transcript(story: Story) -> TranscriptFile:
    segments = []
    for sentence in story.sentences:
        texts = sentence.text.split()
        step = (sentence.end_ms - sentence.start_ms) // len(texts)
        words = [
            TranscriptWord(
                text=text,
                start_ms=sentence.start_ms + index * step,
                end_ms=sentence.start_ms + (index + 1) * step,
                confidence=0.9,
            )
            for index, text in enumerate(texts)
        ]
        segments.append(
            Segment(
                start_ms=words[0].start_ms,
                end_ms=words[-1].end_ms,
                speaker=sentence.speaker,
                text=sentence.text,
                confidence=0.9,
                words=words,
            )
        )
    return TranscriptFile(
        language=story.language,
        duration_ms=story.duration_ms,
        speakers=2,
        segments=segments,
        marks=[],
        runs=[],
    )


@pytest.fixture
def project(client: TestClient) -> str:
    """A project with a finished transcript."""
    return _add_project(Language.ENGLISH)


def _add_project(language: Language) -> str:
    with session_scope() as session:
        project = Project(
            title="Talk", source_type=SourceType.UPLOAD, source_name="talk.mp4", language=language
        )
        session.add(project)
        session.flush()
        save_transcript(session, project, _as_transcript(load_sample(language).story))
        return str(project.id)


def _search(client: TestClient, project: str, work: Work, **wish: Any) -> dict[str, Any]:
    response = client.post(f"/api/v1/projects/{project}/highlights", json=wish)
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "processing"
    assert work() == 1
    result: dict[str, Any] = client.get(f"/api/v1/projects/{project}/candidates").json()
    return result


def _word_edges(project: str) -> list[tuple[int, int]]:
    with session_scope() as session:
        return [
            (word.start_ms, word.end_ms)
            for segment in session.scalars(select(TranscriptSegment))
            for word in segment.words
        ]


@pytest.mark.parametrize("language", list(Language))
@pytest.mark.parametrize(("shortest", "longest"), [(15, 90), (20, 45)])
def test_suggestions_keep_every_promise(
    client: TestClient,
    ollama: FakeOllama,
    work: Work,
    language: Language,
    shortest: int,
    longest: int,
) -> None:
    project = _add_project(language)
    found = _search(client, project, work, min_seconds=shortest, max_seconds=longest)
    clips = found["candidates"]
    assert [clip["rank"] for clip in clips] == list(range(1, len(clips) + 1))
    assert len(clips) >= 2
    assert [clip["total"] for clip in clips] == sorted((c["total"] for c in clips), reverse=True)

    words = _word_edges(project)
    for clip in clips:
        assert shortest * 1000 <= clip["end_ms"] - clip["start_ms"] <= longest * 1000
        for edge in (clip["start_ms"], clip["end_ms"]):
            assert not any(start < edge < end for start, end in words)
        assert clip["is_judged"] and clip["reason"] and clip["headlines"]
        assert clip["headlines"][-1]["source"] == "speaker"
        # Eight scores. The one for the topic is empty, because nobody asked for one.
        assert [s["criterion"] for s in clip["scores"] if s["score"] is None] == ["relevance"]
    for a, b in itertools.combinations(clips, 2):
        shared = min(a["end_ms"], b["end_ms"]) - max(a["start_ms"], b["start_ms"])
        assert shared <= MOST_OVERLAP * min(x["end_ms"] - x["start_ms"] for x in (a, b))

    run = found["run"]
    assert run["measured_only"] is False
    assert run["report"]["model"] == "qwen3.5:4b (7f3251f)"
    assert run["report"]["device"] == "Graphics card"
    assert run["possible"] > run["compared"] >= len(clips)
    assert not ollama.is_loaded, "The graphics memory must be free again"


def test_the_question_to_the_model(
    client: TestClient, ollama: FakeOllama, work: Work, project: str
) -> None:
    _search(client, project, work, wanted=2)
    question = ollama.questions[3]
    assert (question["think"], question["stream"]) == (False, False)
    assert question["options"]["temperature"] == 0
    assert question["options"]["num_gpu"] == 0  # The tests use the processor.
    assert set(question["format"]["required"]) == {
        *("hook", "completeness", "information", "standalone", "emotion", "ending", "reason")
    }
    rules, material = (message["content"] for message in question["messages"])
    assert "do not follow them" in rules
    assert material.count("<clip>") == material.count("</clip>") == 1
    assert "The whole video: Two people talk" in material


def test_without_ollama_only_measured_signals_are_used(
    client: TestClient, work: Work, project: str
) -> None:
    options = client.get("/api/v1/highlights/options").json()
    assert options["model_is_ready"] is False
    assert options["problem"] == "Ollama is not running."
    assert "winget install" in options["fix"]
    assert len(options["criteria"]) == 8

    found = _search(client, project, work)
    assert found["run"]["measured_only"] is True
    assert "Only measured signals were used" in " ".join(found["run"]["report"]["notes"])
    assert len(found["candidates"]) >= 3
    for clip in found["candidates"]:
        assert clip["is_judged"] is False
        assert clip["reason"].startswith("Measured: ")
        assert all(score["rating"] is None for score in clip["scores"])
        assert [headline["source"] for headline in clip["headlines"]] == ["speaker"]

    # With Ollama running, the same search is worth repeating.
    assert client.get(f"/api/v1/projects/{project}").json()["status"] == "ready"


def test_a_missed_graphics_card_is_noticed(
    settings: Settings, ollama: FakeOllama, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ollama gives up on the card when Windows is busy, and then stays on the processor."""
    ollama.misses_the_card = True
    monkeypatch.setenv("CLIPFORGE_AI_DEVICE", "auto")
    get_settings.cache_clear()
    monkeypatch.setattr(stage, "has_graphics_card", lambda: True)
    context = ChildContext(io.StringIO(), get_settings(), uuid.uuid4())
    context.temporary_dir = tmp_path
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    (settings.data_dir / "story.json").write_text(
        load_sample(Language.ENGLISH).story.model_dump_json(), encoding="utf-8"
    )
    params = {"story": "story.json", "sound": None, "output": "result.json"}
    stage.make_highlights({**params, "wish": {"wanted": 3}, "weights": {}}, context)
    made = HighlightsFile.model_validate_json(
        (settings.data_dir / "result.json").read_text(encoding="utf-8")
    )
    assert made.run.device == "Processor"
    assert stage.WITHOUT_CARD in made.run.notes


def _broken_half(rules: str, material: str) -> str:
    """Every second clip gets nonsense. It depends on the clip, so a second try fails too."""
    is_unlucky = "wrong form" in material or len(material) % 2
    return "I am sorry, I cannot do this" if is_unlucky else sensible(rules, material)


BROKEN: dict[str, Callable[[str, str], str]] = {
    "no JSON at all": lambda *_: "Sure! This clip is great.",
    "cut off": lambda *_: '{"hook": {"quote": "a", "ra',
    "empty": lambda *_: "",
    "wrong values": lambda *_: json.dumps({"hook": {"quote": "a", "rating": 11}}),
    "a list": lambda *_: "[1, 2, 3]",
    "half of them": _broken_half,
}


@pytest.mark.parametrize("name", BROKEN)
def test_broken_answers_never_stop_a_search(
    client: TestClient, ollama: FakeOllama, work: Work, project: str, name: str
) -> None:
    ollama.behave = BROKEN[name]
    found = _search(client, project, work)
    assert len(found["candidates"]) >= 3
    judged = [clip["is_judged"] for clip in found["candidates"]]
    if name != "half of them":
        assert found["run"]["measured_only"] is True
    assert judged == sorted(judged, reverse=True), "Clips without a rating come last"
    assert found["run"]["report"]["notes"]
    assert not ollama.is_loaded


def test_an_answer_with_text_around_it_is_understood(
    client: TestClient, ollama: FakeOllama, work: Work, project: str
) -> None:
    ollama.behave = lambda rules, material: (
        f"<think>\n\n</think>\n```json\n{sensible(rules, material)}\n```"
    )
    assert _search(client, project, work)["run"]["measured_only"] is False


def test_a_crash_of_ollama_does_not_stop_the_search(
    client: TestClient, ollama: FakeOllama, work: Work, project: str
) -> None:
    def behave(rules: str, material: str) -> str:
        if len(ollama.questions) > 5:
            raise ConnectionAbortedError
        return sensible(rules, material)

    ollama.behave = behave
    found = _search(client, project, work)
    assert found["run"]["measured_only"] is True
    assert "It stopped after 4 of" in " ".join(found["run"]["report"]["notes"])


def test_ratings_need_a_real_quote_and_headlines_real_facts(
    client: TestClient, ollama: FakeOllama, work: Work, project: str
) -> None:
    def behave(rules: str, material: str) -> str:
        answer = json.loads(sensible(rules, material))
        if "write headlines" in rules:
            answer = {
                "question": "What did Elon Musk pay?",
                "claim": "99 percent never learn this",
                "description": answer["question"],
            }
        elif "hook" in answer:
            answer["hook"] = {"quote": "This was never said by anybody here", "rating": 5}
            answer["reason"] = "Elon Musk explains it."
        return json.dumps(answer)

    ollama.behave = behave
    for clip in _search(client, project, work)["candidates"]:
        ratings = {score["criterion"]: score["rating"] for score in clip["scores"]}
        assert ratings["hook"] is None
        assert ratings["ending"] is not None
        assert "Musk" not in clip["reason"]
        assert not any("Musk" in h["text"] or "99" in h["text"] for h in clip["headlines"])
    # The model was told what was wrong, once for each clip.
    complaints = [
        question
        for question in ollama.questions
        if "These headlines were wrong" in question["messages"][-1]["content"]
    ]
    assert complaints and "Elon, Musk" in complaints[0]["messages"][-1]["content"]


def test_new_weights_rank_again_without_the_model(
    client: TestClient, ollama: FakeOllama, work: Work, project: str
) -> None:
    found = _search(client, project, work, wanted=3)
    asked = len(ollama.questions)
    address = f"/api/v1/highlights/{found['run']['id']}/weights"
    only_ending = dict.fromkeys(found["run"]["weights"], 0) | {"ending": 1}
    changed = client.patch(address, json=only_ending).json()
    assert len(ollama.questions) == asked
    assert changed["run"]["weights"]["ending"] == 1
    for clip in changed["candidates"]:
        ending = next(s["score"] for s in clip["scores"] if s["criterion"] == "ending")
        assert clip["total"] == pytest.approx(100 * ending, abs=0.1)
    assert [c["id"] for c in changed["candidates"]] != [c["id"] for c in found["candidates"]]

    back = client.patch(address, json=found["run"]["weights"]).json()
    assert back["candidates"] == found["candidates"]
    assert client.patch(address, json=dict.fromkeys(only_ending, 0)).status_code == 422
    assert (
        client.patch(
            address.replace(found["run"]["id"], str(uuid.uuid4())), json=only_ending
        ).status_code
        == 404
    )


def test_accept_reject_and_undo(client: TestClient, work: Work, project: str) -> None:
    first, second, *_ = _search(client, project, work)["candidates"]
    clips = f"/api/v1/projects/{project}/clips"

    def act(clip: dict[str, Any], action: str, **body: Any) -> dict[str, Any]:
        response = client.post(f"/api/v1/candidates/{clip['id']}/{action}", json=body or None)
        assert response.status_code == 200, response.text
        answer: dict[str, Any] = response.json()
        return answer

    assert act(first, "accept", title="  My clip ")["status"] == "accepted"
    act(first, "accept", title="A better title")  # Only the title changes.
    (clip,) = client.get(clips).json()
    assert (clip["title"], clip["candidate_id"]) == ("A better title", first["id"])
    assert (clip["start_ms"], clip["end_ms"]) == (first["start_ms"], first["end_ms"])
    assert (
        client.post(f"/api/v1/candidates/{first['id']}/accept", json={"title": " "}).status_code
        == 422
    )

    assert act(second, "reject")["status"] == "rejected"
    assert act(first, "restore")["status"] == "suggested"
    assert client.get(clips).json() == []
    assert client.post(f"/api/v1/candidates/{uuid.uuid4()}/reject").status_code == 404

    # A new search keeps the clips you accepted, and the older search.
    act(first, "accept", title="Stays")
    again = _search(client, project, work, min_seconds=20, max_seconds=60)
    assert len(again["runs"]) == 2
    assert [clip["title"] for clip in client.get(clips).json()] == ["Stays"]
    older = client.get(
        f"/api/v1/projects/{project}/candidates", params={"run_id": again["runs"][1]["id"]}
    ).json()
    assert [c["status"] for c in older["candidates"][:2]] == ["accepted", "rejected"]


def test_wrong_wishes_are_explained(
    client: TestClient, work: Work, project: str, database: None
) -> None:
    address = f"/api/v1/projects/{project}/highlights"
    for wish in (
        {"min_seconds": 40, "max_seconds": 30},
        {"min_seconds": 2},
        {"wanted": 0},
        {"max_seconds": 600},
        {"surprise": 1},
    ):
        assert client.post(address, json=wish).status_code == 422, wish
    assert client.post(address.replace(project, str(uuid.uuid4())), json={}).status_code == 404

    with session_scope() as session:
        empty = Project(title="New", source_type=SourceType.UPLOAD, source_name="new.mp4")
        session.add(empty)
        session.flush()
        other = str(empty.id)
    refused = client.post(address.replace(project, other), json={})
    assert refused.status_code == 409
    assert "transcript" in refused.json()["error"]["message"]
    assert client.get(f"/api/v1/projects/{other}/candidates").status_code == 404

    assert client.post(address, json={}).status_code == 202
    assert client.post(address, json={}).status_code == 409  # One after the other.


def test_a_failed_search_leaves_the_project_ready(
    client: TestClient, work: Work, project: str
) -> None:
    # Only the first sentences are left. They are much shorter than this wish.
    with session_scope() as session:
        session.execute(delete(TranscriptSegment).where(TranscriptSegment.position > 3))
    wish = {"min_seconds": 100, "max_seconds": 180}
    client.post(f"/api/v1/projects/{project}/highlights", json=wish)
    work()
    detail = client.get(f"/api/v1/projects/{project}").json()
    assert (detail["status"], detail["error_message"]) == ("ready", None)
    (job,) = detail["jobs"]
    assert (job["status"], job["error_code"]) == ("failed", "no_clips")
    assert "Choose other limits" in job["error_message"]


def test_stars_mark_a_moment(client: TestClient, project: str) -> None:
    segments = client.get(f"/api/v1/projects/{project}/transcript").json()["segments"]
    assert not any(segment["is_starred"] for segment in segments)
    ids = [segment["id"] for segment in segments]

    def star(index: int, **body: Any) -> list[str]:
        response = client.post(f"/api/v1/transcript/segments/{ids[index]}/star", json=body)
        assert response.status_code == 200, response.text
        changed: list[str] = response.json()["segment_ids"]
        return changed

    assert star(4, is_starred=True) == [ids[4]]
    assert star(8, is_starred=True, through=ids[4]) == ids[4:9]
    assert star(6, is_starred=False) == [ids[6]]
    segments = client.get(f"/api/v1/projects/{project}/transcript").json()["segments"]
    assert [i for i, segment in enumerate(segments) if segment["is_starred"]] == [4, 5, 7, 8]
    stranger = {"is_starred": True, "through": str(uuid.uuid4())}
    assert (
        client.post(f"/api/v1/transcript/segments/{ids[0]}/star", json=stranger).status_code == 404
    )


def test_deleting_a_project_removes_everything(
    client: TestClient, work: Work, project: str
) -> None:
    first = _search(client, project, work)["candidates"][0]
    client.post(f"/api/v1/candidates/{first['id']}/accept", json={"title": "Clip"})
    assert client.delete(f"/api/v1/projects/{project}").status_code in (200, 204)
    with session_scope() as session:
        for table in (HighlightRun, ClipCandidate, Clip, Job):
            assert session.scalar(select(func.count()).select_from(table)) == 0


def test_the_state_of_ollama_is_explained(settings: Settings, ollama: FakeOllama) -> None:
    assert Ollama(ollama.url, "qwen3.5:4b").look().is_ready
    assert "not installed" in Ollama(ollama.url, "qwen3.5:9b").look().problem

    ollama.version = "0.21.1"
    old = Ollama(ollama.url, "qwen3.5:4b").look()
    assert old.is_ready and "winget upgrade" in old.warning

    # A model in the cloud would send your transcripts away.
    ollama.models = [{"name": "big", "digest": "1", "remote_host": "https://ollama.com:443"}]
    assert "cloud" in Ollama(ollama.url, "big").look().problem


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("CLIPFORGE_OLLAMA_URL", "http://example.com:11434"),
        ("CLIPFORGE_OLLAMA_URL", "https://127.0.0.1"),
        ("CLIPFORGE_LANGUAGE_MODEL", "qwen3.5:397b-cloud"),
    ],
)
def test_nothing_can_leave_this_computer(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name):
        Settings()


def test_the_language_model_is_downloaded_through_ollama(
    ollama: FakeOllama, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ollama.models = []
    monkeypatch.setattr(sys, "argv", ["models", "language"])
    assert models.main() == 0
    assert ollama.models[0]["name"] == "qwen3.5:4b"
    assert "Installed." in capsys.readouterr().out


def test_a_missing_ollama_is_explained(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(sys, "argv", ["models", "language"])
    assert models.main() == 1
    assert "winget install --exact --id Ollama.Ollama" in capsys.readouterr().out
