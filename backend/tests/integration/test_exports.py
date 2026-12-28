"""From your choices to a finished file: API, database, worker process and FFmpeg."""

import uuid
from collections.abc import Callable
from fractions import Fraction
from typing import Any

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from clipforge.core.config import Settings
from clipforge.db.models import (
    CandidateStatus,
    CaptionTemplate,
    Clip,
    ClipCandidate,
    ClipFraming,
    ClipVersion,
    CropPart,
    HighlightRun,
    Job,
    Project,
    Render,
    Transcript,
)
from clipforge.db.session import session_scope
from clipforge.engines.edit.types import EditPlan
from clipforge.engines.media.encoders import CPU_ENCODER, GPU_ENCODER, gpu_encoding_works
from clipforge.engines.media.tools import Tools, ffmpeg, ffprobe
from clipforge.engines.render.types import Size
from clipforge.engines.speech.types import (
    Filler,
    Language,
    Mark,
    MarkKind,
    Segment,
    TranscriptFile,
    TranscriptWord,
)
from clipforge.jobs import dispatch as dispatch_module
from clipforge.jobs.supervisor import Supervisor
from clipforge.services import pipeline, projects, views
from clipforge.services.transcripts import save_transcript
from clipforge.storage.files import Storage
from clipforge.tools.measure_render import make_beeper

Work = Callable[[], int]
FIRST, SECOND = uuid.UUID(int=1), uuid.UUID(int=2)


@pytest.fixture(autouse=True)
def sent(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    messages: list[uuid.UUID] = []
    monkeypatch.setattr(dispatch_module, "dispatch", lambda job_id, _: messages.append(job_id))
    steps = tuple(step for step in pipeline.STEPS if step.stage not in pipeline.SPEECH_STAGES)
    for module in (pipeline, projects, views):
        monkeypatch.setattr(module, "STEPS", steps)
    return messages


@pytest.fixture
def work(settings: Settings, sent: list[uuid.UUID]) -> Work:
    def _work() -> int:
        done = 0
        while sent:
            Supervisor(settings).run(sent.pop(0))
            done += 1
        return done

    return _work


@pytest.fixture(scope="module")
def film(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    path = tmp_path_factory.mktemp("film") / "film.mp4"
    make_beeper(Tools(), path, 12, size=Size(640, 360), rate=Fraction(25))
    # A hum while somebody "speaks", and nearly nothing in between.
    speech = "+".join(f"between(t,{a},{b})" for a, b in ((0.6, 1.0), (3.05, 3.28), (3.4, 7.2)))
    spoken = path.with_name("spoken.mp4")
    ffmpeg(
        Tools(),
        [
            *("-i", str(path), "-f", "lavfi", "-i"),
            f"aevalsrc='0.2*sin(2*PI*200*t)*({speech})+0.0005*random(0)':s=48000:d=12",
            *("-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", str(spoken)),
        ],
    )
    return spoken.read_bytes()


def _transcript() -> TranscriptFile:
    """ "So" ... silence ... "um" "we lost 412 loaves" ... "basically" "in one day." """
    said: list[tuple[str, int, int, Filler | None]] = [
        ("So", 600, 1_000, None),
        ("um,", 3_000, 3_300, Filler.SOUND),
        ("we", 3_400, 3_700, None),
        ("lost", 3_700, 4_100, None),
        ("412", 4_100, 4_900, None),
        ("loaves", 4_900, 5_500, None),
        ("basically", 5_500, 6_100, Filler.WORD),
        ("in", 6_100, 6_300, None),
        ("one", 6_300, 6_600, None),
        ("day.", 6_600, 7_200, None),
    ]
    words = [
        TranscriptWord(text=t, start_ms=a, end_ms=b, filler=f, confidence=0.9)
        for t, a, b, f in said
    ]
    text = " ".join(word.text for word in words)
    segment = Segment(start_ms=600, end_ms=7_200, speaker=0, text=text, confidence=0.9, words=words)
    return TranscriptFile(
        language=Language.ENGLISH,
        duration_ms=12_000,
        speakers=1,
        segments=[segment],
        marks=[Mark(kind=MarkKind.SILENCE, start_ms=1_000, end_ms=3_000)],
        runs=[],
    )


@pytest.fixture
def project(client: TestClient, work: Work, film: bytes) -> str:
    """A prepared video with a transcript, and two accepted clips with vertical frames."""
    response = client.post(
        "/api/v1/projects/upload",
        params={"file_name": "bakery.mp4"},
        content=film,
        headers={"content-type": "application/octet-stream"},
    )
    project_id = uuid.UUID(response.json()["id"])
    assert work() == 4
    with session_scope() as session:
        save_transcript(session, session.get_one(Project, project_id), _transcript())
        session.flush()
        transcript = session.scalars(select(Transcript)).one()
        run = HighlightRun(
            project_id=project_id,
            transcript_id=transcript.id,
            min_ms=1,
            max_ms=2,
            wanted=2,
            possible=2,
        )
        session.add(run)
        session.flush()
        for position, (clip_id, start, end) in enumerate(
            ((FIRST, 500, 8_000), (SECOND, 8_000, 11_000))
        ):
            candidate = ClipCandidate(
                run_id=run.id,
                position=position,
                start_ms=start,
                end_ms=end,
                text="text",
                reason="reason",
                headlines=[{"text": "They lost all loaves", "source": "model"}],
                total=80,
                status=CandidateStatus.ACCEPTED,
            )
            session.add(candidate)
            session.flush()
            session.add(
                Clip(
                    id=clip_id,
                    project_id=project_id,
                    candidate_id=candidate.id,
                    title='Why: "412" loaves?',
                    start_ms=start,
                    end_ms=end,
                )
            )
            session.flush()
            _frame(session, clip_id, start, end)
    return str(project_id)


def _frame(session: Any, clip_id: uuid.UUID, start: int, end: int) -> None:
    window = {"width": 0.3164, "height": 1.0, "points": [{"time_ms": 0, "x": 0.3, "y": 0.0}]}
    session.add(ClipFraming(clip_id=clip_id, path="x", width=640, height=360, people=1, report={}))
    session.add(
        CropPart(
            clip_id=clip_id,
            start_ms=start,
            end_ms=end,
            layout="single",
            people=[0],
            windows=[window],
            reason="speaker",
        )
    )


def _choices(client: TestClient, clip: uuid.UUID = FIRST, **changes: Any) -> dict[str, Any]:
    return {**client.get(f"/api/v1/clips/{clip}").json()["choices"], **changes}


def test_a_clip_becomes_a_finished_file(
    client: TestClient, settings: Settings, work: Work, project: str
) -> None:
    edit = client.get(f"/api/v1/clips/{FIRST}").json()
    assert edit["choices"]["captions"] == "bold"
    assert edit["choices"]["headline"] == 'Why: "412" loaves?'
    assert (edit["is_framed"], edit["versions"], edit["renders"]) == (True, [], [])
    # 360 lines give a vertical window of 202 pixels, and that is enlarged a lot.
    assert [size["enlarged"] for size in edit["sizes"]] == [5.33, 10.67]
    cuts = {cut["kind"]: cut for cut in edit["plan"]["cuts"]}
    assert cuts["silence"]["is_on"]
    assert not cuts["word"]["is_on"]
    assert edit["plan"]["length_ms"] < edit["plan"]["original_ms"] == 7_500

    response = client.post(f"/api/v1/clips/{FIRST}/render", json={})
    assert response.status_code == 202, response.text
    render = response.json()
    assert (render["status"], render["version"], render["height"]) == ("pending", 1, 1920)
    assert client.get(f"/api/v1/renders/{render['id']}/file").status_code == 409
    assert work() == 1

    render = client.get(f"/api/v1/renders/{render['id']}").json()
    assert (render["status"], render["progress"], render["error_message"]) == (
        *("completed", 1.0, None),
    )
    assert render["duration_ms"] == pytest.approx(edit["plan"]["length_ms"], abs=40)
    encoder = GPU_ENCODER if gpu_encoding_works(Tools()) else CPU_ENCODER
    assert render["report"]["encoder"] == encoder
    assert render["report"]["loudness_after"] == pytest.approx(-14, abs=1)

    file = client.get(f"/api/v1/renders/{render['id']}/file", params={"download": True})
    assert "Why%20412%20loaves.mp4" in file.headers["content-disposition"]
    assert len(file.content) == render["size_bytes"]
    part = client.get(f"/api/v1/renders/{render['id']}/file", headers={"range": "bytes=0-9"})
    assert (part.status_code, len(part.content)) == (206, 10)

    path = settings.data_dir / "projects" / project / "exports" / f"{render['id']}.mp4"
    streams = ffprobe(Tools(), path, ["-show_streams"], timeout=30)["streams"]
    assert (streams[0]["width"], streams[0]["height"]) == (1080, 1920)
    assert not list((settings.data_dir / "tmp" / "jobs").iterdir())
    assert client.get(f"/api/v1/projects/{project}").json()["status"] == "ready"


def test_the_same_export_is_not_made_twice(client: TestClient, work: Work, project: str) -> None:
    address = f"/api/v1/clips/{SECOND}/render"
    first = client.post(address, json={}).json()
    assert client.post(address, json={}).json()["id"] == first["id"]
    assert work() == 1
    assert client.post(address, json={}).json()["id"] == first["id"]
    assert work() == 0
    # Another size, another quality or other choices are another file.
    other = client.post(address, json={"height": 3840}).json()
    changed = client.post(address, json={"choices": _choices(client, SECOND, headline="Hi")})
    assert len({first["id"], other["id"], changed.json()["id"]}) == 3
    assert (other["width"], other["version"], changed.json()["version"]) == (2160, 1, 2)
    assert len(client.get(f"/api/v1/projects/{project}/renders").json()) == 3


def test_versions_never_change(client: TestClient, project: str) -> None:
    address = f"/api/v1/clips/{FIRST}/versions"
    one = client.post(address, json=_choices(client, headline="One"))
    assert one.status_code == 201
    assert [v["number"] for v in one.json()["versions"]] == [1]
    # The same choices again change nothing.
    assert len(client.post(address, json=_choices(client)).json()["versions"]) == 1
    two = client.post(address, json=_choices(client, headline="Two", captions="calm")).json()
    assert [v["number"] for v in two["versions"]] == [2, 1]

    # You correct a word later. The old version still knows the old one.
    with session_scope() as session:
        transcript = session.scalars(select(Transcript)).one()
        transcript.segments[0].words[3].text = "found"
    three = client.post(address, json=_choices(client)).json()
    assert len(three["versions"]) == 3
    with session_scope() as session:
        plans = [
            EditPlan.model_validate(version.plan)
            for version in session.scalars(select(ClipVersion).order_by(ClipVersion.number))
        ]
    assert [plan.words[3].text for plan in plans] == ["lost", "lost", "found"]
    assert [plan.headline.text for plan in plans if plan.headline] == ["One", "Two", "Two"]
    # Loaves and lost are in the headlines, and 412 is a number.
    assert [w.text for w in plans[0].words if w.is_strong] == ["lost", "412", "loaves"]

    old = client.post(f"/api/v1/clips/{FIRST}/render", json={"version": 1}).json()
    assert old["version"] == 1
    missing = client.post(f"/api/v1/clips/{FIRST}/render", json={"version": 9})
    assert missing.status_code == 404
    both = {"version": 1, "choices": _choices(client)}
    assert client.post(f"/api/v1/clips/{FIRST}/render", json=both).status_code == 422


def test_trying_choices_saves_nothing(client: TestClient, project: str) -> None:
    address = f"/api/v1/clips/{FIRST}/plan"
    usual = client.post(address, json=_choices(client)).json()
    without = {"shorten_silences": False, "remove_fillers": False}
    longer = client.post(address, json=_choices(client, **without)).json()
    assert longer["length_ms"] == 7_520  # Whole pictures of 40 milliseconds.
    assert not any(cut["is_on"] for cut in longer["cuts"])
    word = next(cut for cut in usual["cuts"] if cut["kind"] == "word")
    shorter = client.post(address, json=_choices(client, switched=[word["key"]])).json()
    assert usual["length_ms"] - shorter["length_ms"] == pytest.approx(600, abs=80)
    none = client.post(address, json=_choices(client, captions=None, zooms=True)).json()
    assert (none["caption_lines"], none["zooms"]) == (0, 1)
    assert client.get(f"/api/v1/clips/{FIRST}").json()["versions"] == []
    assert client.post(address, json={"captions": "nothing"}).status_code == 404
    assert client.post(address, json={"kept_gap_ms": 5}).status_code == 422


def test_an_exact_picture(client: TestClient, project: str) -> None:
    def draw(**changes: Any) -> tuple[Any, float]:
        body = {"choices": _choices(client, **changes), "time_ms": 1_950}
        response = client.post(f"/api/v1/clips/{FIRST}/preview-frame", json=body)
        assert response.status_code == 200, response.text
        assert response.headers["content-type"] == "image/jpeg"
        data = np.frombuffer(response.content, np.uint8)
        time = float(response.headers["x-picture-time-ms"])
        return cv2.imdecode(data, cv2.IMREAD_COLOR), time

    full, time = draw()
    plain, _ = draw(captions=None, headline="")
    assert (full.shape, time) == ((1920, 1080, 3), 1_920)
    difference = np.abs(full.astype(int) - plain).mean(axis=(1, 2))
    assert difference[230:300].max() > 20  # The headline.
    assert difference[1_290:1_380].max() > 20  # The captions.
    assert difference[500:1_200].max() < 4


def test_many_clips_at_once(client: TestClient, work: Work, project: str) -> None:
    """One clip has no frame, one is unknown, and one breaks while it is made."""
    with session_scope() as session:
        clip = Clip(project_id=uuid.UUID(project), title="No frame", start_ms=9_000, end_ms=11_000)
        broken = Clip(project_id=uuid.UUID(project), title="Bad", start_ms=9_000, end_ms=11_000)
        session.add_all([clip, broken])
        session.flush()
        _frame(session, broken.id, 9_000, 11_000)
        ids = [str(FIRST), str(uuid.uuid4()), str(clip.id), str(broken.id), str(SECOND)]
        broken_id = str(broken.id)
    answer = client.post("/api/v1/renders/batch", json={"clip_ids": ids})
    assert answer.status_code == 202
    assert [problem["clip_id"] for problem in answer.json()["problems"]] == [ids[1], ids[2]]
    assert "no vertical frame" in answer.json()["problems"][1]["message"]
    with session_scope() as session:
        job = next(
            job
            for job in session.scalars(select(Job).where(Job.stage == "render"))
            if job.params["clip_id"] == broken_id
        )
        job.params = {**job.params, "source": "projects/not-there.mp4"}
    assert work() == 3
    renders = client.get(f"/api/v1/projects/{project}/renders").json()
    states = {render["clip_id"]: render["status"] for render in renders}
    assert states == {str(FIRST): "completed", broken_id: "failed", str(SECOND): "completed"}
    failed = next(render for render in renders if render["status"] == "failed")
    assert failed["error_message"]
    # The video itself is still fine.
    assert client.get(f"/api/v1/projects/{project}").json()["status"] == "ready"


def test_deleting_an_export(
    client: TestClient, settings: Settings, work: Work, project: str
) -> None:
    render = client.post(f"/api/v1/clips/{SECOND}/render", json={}).json()
    work()
    path = settings.data_dir / "projects" / project / "exports" / f"{render['id']}.mp4"
    assert path.is_file()
    # Removing the clip would also remove its files, so ClipForge asks you to do that first.
    with session_scope() as session:
        candidate_id = session.get_one(Clip, SECOND).candidate_id
    restore = f"/api/v1/candidates/{candidate_id}/restore"
    refused = client.post(restore)
    assert (refused.status_code, "exports" in refused.text) == (409, True)

    assert client.delete(f"/api/v1/renders/{render['id']}").status_code == 204
    assert not path.exists()
    assert client.get(f"/api/v1/renders/{render['id']}").status_code == 404
    assert client.post(restore).status_code == 200


def test_an_export_that_nobody_wants_any_more_leaves_nothing(
    client: TestClient, settings: Settings, work: Work, project: str, sent: list[uuid.UUID]
) -> None:
    render = client.post(f"/api/v1/clips/{SECOND}/render", json={}).json()
    client.post(f"/api/v1/jobs/{render['job_id']}/cancel")
    work()
    state = client.get(f"/api/v1/renders/{render['id']}").json()["status"]
    assert state == "cancelled"
    # Asking again makes a new one.
    again = client.post(f"/api/v1/clips/{SECOND}/render", json={}).json()
    assert again["id"] != render["id"]
    client.delete(f"/api/v1/renders/{again['id']}")
    work()
    folder = settings.data_dir / "projects" / project / "exports"
    assert not folder.exists() or not list(folder.iterdir())


def test_caption_styles_of_your_own(client: TestClient, project: str) -> None:
    address = "/api/v1/caption-templates"
    built_in = client.get(address).json()
    assert [(t["id"], t["is_built_in"]) for t in built_in] == [
        ("bold", True),
        ("calm", True),
        ("spotlight", True),
    ]
    style = {**built_in[0]["style"], "highlight_colour": "#00FF00"}
    mine = client.post(address, json={"name": " Green ", "style": style})
    assert (mine.status_code, mine.json()["name"]) == (201, "Green")
    key = mine.json()["id"]

    saved = client.post(f"/api/v1/clips/{FIRST}/versions", json=_choices(client, captions=key))
    assert saved.status_code == 201
    changed = {**style, "highlight_colour": "#FF0000"}
    assert client.patch(f"{address}/{key}", json={"style": changed}).status_code == 200
    with session_scope() as session:
        plan = EditPlan.model_validate(session.scalars(select(ClipVersion)).one().plan)
    assert plan.captions is not None
    assert plan.captions.highlight_colour == "#00FF00"

    assert client.patch(f"{address}/bold", json={"name": "x"}).status_code == 400
    wrong = {"name": "x", "style": {**style, "colour": "red}{\\pos"}}
    assert client.post(address, json=wrong).status_code == 422
    assert client.delete(f"{address}/{key}").status_code == 204
    # The clip falls back to a style that exists.
    assert client.get(f"/api/v1/clips/{FIRST}").json()["choices"]["captions"] == "bold"


def test_deleting_a_project_deletes_everything(
    client: TestClient, settings: Settings, work: Work, project: str
) -> None:
    client.post(f"/api/v1/clips/{SECOND}/render", json={})
    work()
    assert client.delete(f"/api/v1/projects/{project}").status_code in (200, 204)
    assert not Storage(settings.data_dir).project_dir(uuid.UUID(project)).exists()
    with session_scope() as session:
        for table in (Render, ClipVersion, Clip, Job):
            assert session.scalar(select(func.count()).select_from(table)) == 0
        assert session.scalar(select(func.count()).select_from(CaptionTemplate)) == 0
