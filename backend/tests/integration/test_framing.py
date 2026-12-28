"""The vertical frame: real faces detector, real speaking model, drawn people.

The show has four takes, and it is known exactly who speaks when. See
`small_show` in clipforge/tools/drawn_people.py.
"""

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
    AssetKind,
    Clip,
    ClipFraming,
    CropPart,
    FaceTrack,
    Job,
    MediaAsset,
    Project,
    Shot,
)
from clipforge.db.session import session_scope
from clipforge.engines.media.tools import Tools
from clipforge.engines.speech.types import Language, Segment, TranscriptFile, TranscriptWord
from clipforge.engines.vision.path import holds_face
from clipforge.engines.vision.types import FramingFile, Window
from clipforge.jobs import dispatch as dispatch_module
from clipforge.jobs.supervisor import Supervisor
from clipforge.services import jobs as job_service
from clipforge.services import pipeline, projects, views
from clipforge.services.transcripts import save_transcript
from clipforge.storage.files import Storage
from clipforge.tools import evaluate_framing
from clipforge.tools.drawn_people import small_show

Work = Callable[[], int]
CUTS = [6_000, 18_000, 21_000]
LENGTH = 24_000


@pytest.fixture(autouse=True)
def sent(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    messages: list[uuid.UUID] = []
    monkeypatch.setattr(dispatch_module, "dispatch", lambda job_id, _: messages.append(job_id))
    steps = tuple(step for step in pipeline.STEPS if step.stage not in pipeline.SPEECH_STAGES)
    for module in (pipeline, projects, views):
        monkeypatch.setattr(module, "STEPS", steps)
    return messages


@pytest.fixture(scope="module")
def remembered() -> dict[str, tuple[dict[str, Any], bytes]]:
    """What each stage made the first time."""
    return {}


@pytest.fixture
def work(
    settings: Settings,
    sent: list[uuid.UUID],
    remembered: dict[str, tuple[dict[str, Any], bytes]],
) -> Work:
    """Runs every job that was sent, as a worker does.

    All tests use the same show. So each stage runs only once for real, in its own process,
    and later tests get the same file again. That saves several minutes.
    """
    storage = Storage(settings.data_dir)

    def _run(job_id: uuid.UUID) -> None:
        with session_scope() as session:
            job = session.get(Job, job_id)
            stage, params = (job.stage, job.params) if job else ("", {})
        known = remembered.get(stage)
        if known is None or not params:
            Supervisor(settings).run(job_id)
            with session_scope() as session:
                job = session.get(Job, job_id)
                if job is not None and job.result:
                    path = storage.absolute(job.result["path"])
                    remembered[stage] = (job.result, path.read_bytes())
            return
        result, content = known
        path = storage.absolute(params["output"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        result = {**result, "path": params["output"]}
        following = pipeline.Pipeline(settings)
        with session_scope() as session:
            claim = job_service.claim_job(session, job_id)
        if claim is None:
            return  # Cancelled in the meantime.
        with session_scope() as session:
            assert job_service.complete_job(session, claim, result)
            jobs = following.finish_step(session, job_id, stage, result)
        dispatch_module.dispatch_all(jobs)

    def _work() -> int:
        done = 0
        while sent:
            _run(sent.pop(0))
            done += 1
        return done

    return _work


@pytest.fixture
def clip(
    client: TestClient, sample: Callable[[str], Path], work: Work, tmp_path: Path
) -> dict[str, str]:
    """A prepared show with a transcript, and one clip over its whole length."""
    response = client.post(
        "/api/v1/projects/upload",
        params={"file_name": "show.mp4"},
        content=sample("show.mp4").read_bytes(),
        headers={"content-type": "application/octet-stream"},
    )
    project_id = response.json()["id"]
    assert work() == 4  # Picture, sound, preview and camera cuts.
    _, _, turns = small_show(Tools(), tmp_path)
    with session_scope() as session:
        project = session.get_one(Project, uuid.UUID(project_id))
        segments = [
            Segment(
                start_ms=turn.start_ms,
                end_ms=turn.end_ms,
                speaker=turn.speaker,
                text="words",
                confidence=0.9,
                words=[
                    TranscriptWord(
                        text="words", start_ms=turn.start_ms, end_ms=turn.end_ms, confidence=0.9
                    )
                ],
            )
            for turn in turns
        ]
        transcript = TranscriptFile(
            language=Language.ENGLISH,
            duration_ms=LENGTH,
            speakers=2,
            segments=segments,
            marks=[],
            runs=[],
        )
        save_transcript(session, project, transcript)
        clip = Clip(project_id=project.id, title="The show", start_ms=0, end_ms=LENGTH)
        session.add(clip)
        session.flush()
        return {"project": project_id, "id": str(clip.id)}


def _frame(client: TestClient, work: Work, clip: dict[str, str]) -> dict[str, Any]:
    response = client.post(f"/api/v1/clips/{clip['id']}/reframe")
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "processing"
    assert work() == 1
    result = client.get(f"/api/v1/clips/{clip['id']}/crop")
    assert result.status_code == 200, result.text
    crop: dict[str, Any] = result.json()
    return crop


def _file(settings: Settings, clip: dict[str, str]) -> FramingFile:
    with session_scope() as session:
        path = session.scalars(select(ClipFraming.path)).one()
    return FramingFile.model_validate_json(
        Storage(settings.data_dir).absolute(path).read_text(encoding="utf-8")
    )


def test_a_show_becomes_vertical(
    client: TestClient, settings: Settings, work: Work, clip: dict[str, str]
) -> None:
    with session_scope() as session:
        shots = session.scalars(select(Shot).order_by(Shot.position)).all()
        assert [shot.start_ms for shot in shots] == [0, *CUTS]
        assert shots[-1].end_ms == pytest.approx(LENGTH, abs=50)

    crop = _frame(client, work, clip)
    parts = crop["parts"]
    # The parts cover the clip without a hole.
    assert [part["start_ms"] for part in parts[1:]] == [part["end_ms"] for part in parts[:-1]]
    assert (parts[0]["start_ms"], parts[-1]["end_ms"]) == (0, LENGTH)
    # No part crosses a camera cut, so no window can slide over one.
    assert set(CUTS) <= {part["start_ms"] for part in parts}

    walk, *talk, slide, close = parts
    assert (walk["layout"], walk["reason"]) == ("single", "one_person")
    assert (slide["layout"], slide["reason"], slide["windows"]) == ("fit", "no_face", [])
    assert (close["layout"], close["reason"]) == ("single", "one_person")
    # In the second take, the left one speaks for only half a second more. That is too
    # short to show him. Then the right one speaks, and then the left one again.
    left, right = _people_from_left(crop, 1)
    assert [part["people"] for part in talk] == [[right], [left]]
    assert {part["reason"] for part in talk} == {"speaker"}
    # The picture changes shortly before the next one begins, and never in his sentence.
    assert talk[0]["end_ms"] == pytest.approx(13_972 - 160, abs=80)
    assert not any(part["needs_check"] for part in parts)

    names = {person["number"]: person["name"] for person in crop["people"]}
    assert (names[left], names[right]) == ("Speaker A", "Speaker B")
    assert crop["report"]["device"] == "Processor"

    made = _file(settings, clip)
    inside = _faces_inside(made)
    assert min(inside) >= 0.98


def _people_from_left(crop: dict[str, Any], shot: int) -> list[int]:
    begin = crop["shots"][shot]["start_ms"]
    faces = [face for face in crop["faces"] if face["start_ms"] == begin]
    return [face["person"] for face in sorted(faces, key=lambda face: face["boxes"][0][0])]


def _faces_inside(made: FramingFile) -> list[float]:
    import numpy as np

    from clipforge.engines.vision.framing import RATE, boxes_of, from_data

    shares = []
    for part in made.parts:
        first = -(-(part.start_ms - made.start_ms) * RATE // 1000)
        last = (part.end_ms - made.start_ms) * RATE // 1000 - 1
        tracks = [t for t in map(from_data, made.tracks) if t.first <= last and t.last >= first]
        for person, window in zip(part.people, part.windows, strict=True):
            boxes = boxes_of(tracks, [person], first, last)
            times = made.start_ms + np.arange(first, last + 1) * 1000 / RATE
            shares.append(float(holds_face(window, times, boxes).mean()))
    return shares


def test_your_choice_survives_a_new_run(
    client: TestClient, settings: Settings, work: Work, clip: dict[str, str]
) -> None:
    address = f"/api/v1/clips/{clip['id']}/crop"
    before = _frame(client, work, clip)["parts"]
    right_one, slide = before[1], before[3]

    # A window at a fixed place, a cut in the middle, and a check mark.
    fixed = {"part_id": right_one["id"], "layout": "centre", "x": 0.2, "y": 0.5}
    changed = client.put(address, json=fixed)
    assert changed.status_code == 200, changed.text
    mine = next(p for p in changed.json()["parts"] if p["id"] == right_one["id"])
    assert (mine["layout"], mine["reason"], mine["is_manual"]) == ("centre", "manual", True)
    window = Window.model_validate(mine["windows"][0])
    assert window.at(0)[0] + window.width / 2 == pytest.approx(0.2, abs=0.001)

    cut = client.post(f"/api/v1/crop-parts/{slide['id']}/cut", json={"time_ms": 19_000})
    assert cut.status_code == 200, cut.text
    assert len(cut.json()["parts"]) == len(before) + 1
    checked = client.post(f"/api/v1/crop-parts/{before[0]['id']}/check", json={"is_checked": True})
    mine_before = [p for p in checked.json()["parts"] if p["is_manual"] or p["is_checked"]]
    assert len(mine_before) == 4

    again = _frame(client, work, clip)["parts"]
    mine_after = [p for p in again if p["is_manual"] or p["is_checked"]]
    assert [_choice(p) for p in mine_after] == [_choice(p) for p in mine_before]
    assert [p["start_ms"] for p in again[1:]] == [p["end_ms"] for p in again[:-1]]

    # Back to automatic, for the whole shot.
    reset = client.post(f"/api/v1/crop-parts/{right_one['id']}/reset").json()["parts"]
    assert [_choice(p) for p in reset][1:3] == [_choice(p) for p in before][1:3]


def _choice(part: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in part.items() if key not in ("id", "visible")}


def test_layouts_by_hand(client: TestClient, work: Work, clip: dict[str, str]) -> None:
    address = f"/api/v1/clips/{clip['id']}/crop"
    crop = _frame(client, work, clip)
    left, right = _people_from_left(crop, 1)
    talk = crop["parts"][1]

    def put(**change: Any) -> Any:
        return client.put(address, json={"part_id": talk["id"], **change})

    split = put(layout="split", people=[left, right]).json()["parts"][1]
    assert len(split["windows"]) == 2
    a, b = (Window.model_validate(window) for window in split["windows"])
    assert a.width * 16 / (a.height * 9) == pytest.approx(9 / 8, abs=0.01)
    # Each half shows its own person, and not the other one.
    assert a.at(6_500)[0] + a.width < 0.65 < b.at(6_500)[0] + b.width / 2

    other = put(layout="single", people=[right]).json()["parts"][1]
    assert other["windows"][0]["points"][0]["x"] > 0.5
    assert put(layout="fit").json()["parts"][1]["windows"] == []

    for wrong in (
        {"layout": "single"},
        {"layout": "split", "people": [left, left]},
        {"layout": "centre", "x": 1.5, "y": 0.5},
    ):
        assert put(**wrong).status_code == 422, wrong
    walker = crop["parts"][0]["people"][0]
    missing = put(layout="single", people=[walker])
    assert missing.status_code == 400
    assert "cannot be seen" in missing.json()["error"]["message"]
    cut = f"/api/v1/crop-parts/{talk['id']}/cut"
    assert client.post(cut, json={"time_ms": talk["start_ms"] + 50}).status_code == 409
    assert client.post(cut, json={"time_ms": 23_000}).status_code == 409


def test_the_check_video(client: TestClient, work: Work, clip: dict[str, str]) -> None:
    address = f"/api/v1/clips/{clip['id']}/check-video"
    assert client.post(address).status_code == 404  # Not framed yet.
    _frame(client, work, clip)
    assert client.get(f"{address}/file").status_code == 404
    assert client.post(address).status_code == 202
    assert client.post(address).status_code == 409
    assert work() == 1
    video = client.get(f"{address}/file", headers={"Range": "bytes=0-99"})
    assert (video.status_code, len(video.content)) == (206, 100)
    crop = client.get(f"/api/v1/clips/{clip['id']}/crop").json()
    assert crop["check_video_at"] is not None
    named = client.get(f"{address}/file", params={"download": True})
    assert "The%20show%20%28check%29.mp4" in named.headers["content-disposition"]


def test_requests_that_do_not_fit(
    client: TestClient, settings: Settings, work: Work, clip: dict[str, str]
) -> None:
    unknown = uuid.uuid4()
    assert client.post(f"/api/v1/clips/{unknown}/reframe").status_code == 404
    not_yet = client.get(f"/api/v1/clips/{clip['id']}/crop")
    assert not_yet.json()["error"]["code"] == "not_framed"

    assert client.post(f"/api/v1/projects/{clip['project']}/reframe").status_code == 202
    twice = client.post(f"/api/v1/clips/{clip['id']}/reframe")
    assert twice.status_code == 409
    job = client.get("/api/v1/jobs", params={"project_id": clip["project"]}).json()["items"][0]
    assert (job["stage"], job["clip_id"]) == ("framing", clip["id"])
    client.post(f"/api/v1/jobs/{job['id']}/cancel")
    work()
    project = client.get(f"/api/v1/projects/{clip['project']}").json()
    assert (project["status"], project["progress"]) == ("ready", 1.0)

    with session_scope() as session:
        preview = session.scalars(
            select(MediaAsset.path).where(MediaAsset.kind == AssetKind.PREVIEW)
        ).one()
    Storage(settings.data_dir).absolute(preview).unlink()
    gone = client.post(f"/api/v1/clips/{clip['id']}/reframe")
    assert gone.status_code == 409
    assert "Prepare the video again" in gone.json()["error"]["message"]


def test_a_project_from_before_camera_cuts(
    client: TestClient, work: Work, clip: dict[str, str]
) -> None:
    """Its project has no list of cuts. Then they are searched inside the clip."""
    with session_scope() as session:
        for row in session.scalars(select(Shot)):
            session.delete(row)
        for asset in session.scalars(select(MediaAsset).where(MediaAsset.kind == "shots")):
            session.delete(asset)
        for old in session.scalars(select(Job).where(Job.stage == "shots")):
            session.delete(old)
    project = client.get(f"/api/v1/projects/{clip['project']}").json()
    assert "shots" not in {step["stage"] for step in project["steps"]}
    assert (project["status"], project["progress"]) == ("ready", 1.0)
    crop = _frame(client, work, clip)
    assert [shot["start_ms"] for shot in crop["shots"]] == [0, *CUTS]


def test_deleting_removes_rows_and_files(
    client: TestClient, settings: Settings, work: Work, clip: dict[str, str]
) -> None:
    _frame(client, work, clip)
    folder = Storage(settings.data_dir).clip_path(
        uuid.UUID(clip["project"]), uuid.UUID(clip["id"]), ""
    )
    assert json.loads((folder / "framing.json").read_text(encoding="utf-8"))["people"] >= 3
    assert client.delete(f"/api/v1/projects/{clip['project']}").status_code in (200, 204)
    assert not folder.exists()
    with session_scope() as session:
        for table in (Shot, ClipFraming, FaceTrack, CropPart, Clip):
            assert session.scalar(select(func.count()).select_from(table)) == 0


def test_the_measuring_commands(
    client: TestClient,
    settings: Settings,
    work: Work,
    clip: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(evaluate_framing, "REPORT", tmp_path / "clip-framing.md")
    assert evaluate_framing.main() == 1
    assert "frame it" in capsys.readouterr().out

    crop = _frame(client, work, clip)
    walk, right_one, left_one, slide, _ = crop["parts"]
    evaluate_framing.main()
    assert "You have not checked any part yet" in capsys.readouterr().out
    # One part is right, and one gets the other person.
    client.post(f"/api/v1/crop-parts/{right_one['id']}/check", json={"is_checked": True})
    other = {"part_id": left_one["id"], "layout": "single", "people": right_one["people"]}
    client.put(f"/api/v1/clips/{clip['id']}/crop", json=other)
    client.put(
        f"/api/v1/clips/{clip['id']}/crop", json={"part_id": slide["id"], "layout": "centre"}
    )
    assert evaluate_framing.main() == 0
    text = (tmp_path / "clip-framing.md").read_text(encoding="utf-8")
    assert "| show | The show | 100% |" in text
    # 5.2 seconds of the right one were right. 3.5 seconds of the left one were not.
    assert "Right person: 5" in text or "Right person: 6" in text
    assert "2 parts |" in text
    assert walk["layout"] == "single"
