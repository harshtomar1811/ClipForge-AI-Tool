"""Projects through the API, with real files, real FFmpeg and real child processes.

These tests are about files. The steps for speech and for camera cuts are left out here.
test_transcripts.py and test_framing.py cover them.
"""

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import func, select

from clipforge.core.config import Settings, get_settings
from clipforge.core.errors import QueueUnavailableError
from clipforge.db.models import AssetKind, Job, MediaAsset, Project
from clipforge.db.session import session_scope
from clipforge.jobs import dispatch as dispatch_module
from clipforge.jobs import supervisor as supervisor_module
from clipforge.jobs.supervisor import Supervisor
from clipforge.services import pipeline, projects, uploads, views

API = "/api/v1/projects"
LINK = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
Sample = Callable[[str], Path]
Upload = Callable[..., Response]


@pytest.fixture(autouse=True)
def sent(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    """Replaces the queue, and remembers which jobs would have been sent."""
    messages: list[uuid.UUID] = []
    monkeypatch.setattr(dispatch_module, "dispatch", lambda job_id, _: messages.append(job_id))
    return messages


@pytest.fixture(autouse=True)
def _no_speech(monkeypatch: pytest.MonkeyPatch) -> None:
    left_out = {*pipeline.SPEECH_STAGES, "shots"}
    steps = tuple(step for step in pipeline.STEPS if step.stage not in left_out)
    for module in (pipeline, projects, views):
        monkeypatch.setattr(module, "STEPS", steps)


@pytest.fixture
def upload(client: TestClient, sample: Sample) -> Upload:
    def _upload(name: str = "talk.mp4", **query: Any) -> Response:
        path = sample(name)
        return client.post(
            f"{API}/upload",
            params={"file_name": name, **query},
            content=path.read_bytes(),
            headers={"content-type": "application/octet-stream"},
        )

    return _upload


@pytest.fixture
def work(settings: Settings, sent: list[uuid.UUID]) -> Callable[[], int]:
    """Does what a worker does: runs every job that was sent, until none is left."""

    def _work() -> int:
        done = 0
        while sent:
            Supervisor(settings).run(sent.pop(0))
            done += 1
        return done

    return _work


def _code(response: Response) -> str:
    return str(response.json()["error"]["code"])


def _files(settings: Settings) -> list[str]:
    root = settings.data_dir
    folders = (root / "projects", root / "tmp")
    return sorted(
        path.relative_to(root).as_posix()
        for folder in folders
        for path in folder.rglob("*")
        if path.is_file()
    )


@pytest.mark.parametrize("extension", [".mp4", ".mov", ".mkv", ".webm", ".avi"])
def test_a_video_of_every_format_becomes_a_ready_project(
    client: TestClient, upload: Upload, work: Callable[[], int], extension: str
) -> None:
    response = upload(f"talk{extension}")
    assert response.status_code == 201
    project = response.json()
    assert (project["title"], project["status"]) == ("talk", "processing")
    assert (project["width"], project["height"]) == (640, 360)

    assert work() == 3
    project = client.get(f"{API}/{project['id']}").json()
    assert (project["status"], project["progress"]) == ("ready", 1.0)
    assert {asset["kind"] for asset in project["assets"]} == {
        "source",
        "audio",
        "preview",
        "thumbnail",
    }
    assert client.get(f"/api/v1/media/{project['thumbnail_id']}/file").content[:2] == b"\xff\xd8"


def test_an_uneven_video_gets_a_steady_copy_first(
    client: TestClient, upload: Upload, work: Callable[[], int]
) -> None:
    project = upload("uneven.mp4").json()
    waiting = {step["stage"] for step in project["steps"] if step["status"] is None}
    assert waiting == {"audio", "preview"}

    assert work() == 4
    with session_scope() as session:
        steady = session.scalars(
            select(MediaAsset).where(MediaAsset.kind == AssetKind.STEADY)
        ).one()
        audio_job = session.scalars(select(Job).where(Job.stage == "audio")).one()
        assert audio_job.params["input"] == steady.path
    assert client.get(f"{API}/{project['id']}").json()["status"] == "ready"


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("cut.mp4", "damaged_file"),
        ("text.mp4", "not_a_video"),
        ("silent.mp4", "no_sound"),
        ("empty.mp4", "empty_file"),
    ],
)
def test_unusable_files_leave_nothing_behind(
    client: TestClient, upload: Upload, settings: Settings, name: str, code: str
) -> None:
    response = upload(name)
    assert (response.status_code, _code(response)) == (422, code)
    assert _files(settings) == []
    assert client.get(API).json()["total"] == 0


def test_a_wrong_file_type_is_refused_before_it_is_sent(client: TestClient) -> None:
    response = client.post(f"{API}/upload", params={"file_name": "notes.pdf"}, content=b"x")
    assert (response.status_code, _code(response)) == (422, "unknown_file_type")


def test_files_over_the_limit_are_refused(settings: Settings) -> None:
    settings = settings.model_copy(update={"max_upload_gb": 0.001})

    async def endless() -> AsyncIterator[bytes]:
        while True:  # Lies about its size, or gives none.
            yield bytes(1024 * 1024)

    with pytest.raises(uploads.UploadTooLargeError):
        asyncio.run(uploads.receive(settings, endless()))
    with pytest.raises(uploads.UploadTooLargeError):
        uploads.check_before_upload(settings, "talk.mp4", 2 * 1024 * 1024)
    assert _files(settings) == []


def test_a_full_disk_is_noticed_before_the_upload(settings: Settings) -> None:
    settings.data_dir.mkdir()
    settings = settings.model_copy(update={"min_free_disk_gb": 10**9})
    with pytest.raises(uploads.DiskFullError):
        uploads.check_before_upload(settings, "talk.mp4", 1)


def test_an_interrupted_upload_leaves_nothing_behind(settings: Settings) -> None:
    async def interrupted() -> AsyncIterator[bytes]:
        yield bytes(5 * 1024 * 1024)
        raise ConnectionError

    with pytest.raises(ConnectionError):
        asyncio.run(uploads.receive(settings, interrupted()))
    assert _files(settings) == []


def test_the_same_file_is_added_twice_only_on_request(upload: Upload) -> None:
    first = upload().json()
    again = upload()
    assert (again.status_code, _code(again)) == (409, "duplicate_video")
    assert again.json()["error"]["details"] == {"project_id": first["id"], "title": "talk"}
    copy = upload(allow_duplicate=True, title="Second try")
    assert (copy.status_code, copy.json()["title"]) == (201, "Second try")


def test_a_file_name_is_never_used_as_a_path(
    client: TestClient, sample: Sample, settings: Settings
) -> None:
    project = client.post(
        f"{API}/upload",
        params={"file_name": "..\\..\\Windows/../मेरा वीडियो.MP4"},
        content=sample("talk.mp4").read_bytes(),
    ).json()
    assert (project["title"], project["source_name"]) == ("मेरा वीडियो", "मेरा वीडियो.MP4")
    assert _files(settings) == [f"projects/{project['id']}/source/original.mp4"]


def test_the_player_can_jump_to_any_point(
    client: TestClient, upload: Upload, sample: Sample
) -> None:
    project = upload().json()
    address = f"/api/v1/media/{project['assets'][0]['id']}/file"
    data = sample("talk.mp4").read_bytes()

    part = client.get(address, headers={"range": "bytes=1000-1999"})
    assert (part.status_code, part.content) == (206, data[1000:2000])
    assert part.headers["content-range"] == f"bytes 1000-1999/{len(data)}"
    end = client.get(address, headers={"range": f"bytes={len(data) - 10}-"})
    assert end.content == data[-10:]
    assert client.get(address, headers={"range": "bytes=999999999-"}).status_code == 416
    saved = client.get(address, params={"download": True})
    assert "talk.mp4" in saved.headers["content-disposition"]


def test_finished_steps_are_skipped_in_under_a_second(
    client: TestClient, upload: Upload, work: Callable[[], int], sent: list[uuid.UUID]
) -> None:
    project = upload().json()
    work()
    started = time.monotonic()
    response = client.post(f"{API}/{project['id']}/prepare")
    assert response.status_code == 202
    assert time.monotonic() - started < 1
    assert (sent, response.json()["status"]) == ([], "ready")


def test_a_missing_file_is_reported_and_made_again(
    client: TestClient, upload: Upload, work: Callable[[], int], settings: Settings
) -> None:
    project = upload().json()
    work()
    preview = settings.data_dir / "projects" / project["id"] / "work" / "preview.mp4"
    preview.unlink()
    before = client.get(f"{API}/{project['id']}").json()
    assert client.get(f"/api/v1/media/{before['preview_id']}/file").status_code == 404

    client.post(f"{API}/{project['id']}/prepare")
    assert work() == 1
    assert preview.is_file()
    assert client.get(f"{API}/{project['id']}").json()["status"] == "ready"


def test_a_failed_step_can_be_tried_again(
    client: TestClient, upload: Upload, work: Callable[[], int], monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:
        project = upload().json()
        patch.setenv("CLIPFORGE_FFMPEG_PATH", "no-such-program")
        get_settings.cache_clear()
        work()
    get_settings.cache_clear()
    broken = client.get(f"{API}/{project['id']}").json()
    assert broken["status"] == "failed"
    assert "was not found" in broken["error_message"]

    for job in broken["jobs"]:
        assert client.post(f"/api/v1/jobs/{job['id']}/retry").json()["status"] == "pending"
    work()
    assert client.get(f"{API}/{project['id']}").json()["status"] == "ready"
    done = client.post(f"/api/v1/jobs/{broken['jobs'][0]['id']}/retry")
    assert done.status_code == 409


def test_a_cancelled_project_can_continue_later(
    client: TestClient, upload: Upload, work: Callable[[], int]
) -> None:
    project = upload().json()
    assert client.post(f"{API}/{project['id']}/cancel").json()["status"] == "cancelled"
    work()
    assert client.get(f"{API}/{project['id']}").json()["status"] == "cancelled"
    assert client.post(f"{API}/{project['id']}/prepare").json()["status"] == "processing"
    work()
    assert client.get(f"{API}/{project['id']}").json()["status"] == "ready"


def test_deleting_removes_rows_and_files(
    client: TestClient, upload: Upload, work: Callable[[], int], settings: Settings
) -> None:
    keep, remove = upload().json(), upload("talk.mov").json()
    work()
    assert client.delete(f"{API}/{remove['id']}").status_code == 204
    assert client.get(f"{API}/{remove['id']}").status_code == 404
    assert all(keep["id"] in name for name in _files(settings))
    with session_scope() as session:
        for model in (Job, MediaAsset):
            owners = set(session.scalars(select(model.project_id)))
            assert owners == {uuid.UUID(keep["id"])}


def test_projects_are_searched_filtered_and_added_up(
    client: TestClient, upload: Upload, work: Callable[[], int]
) -> None:
    upload(title="Interview 100%")
    work()
    upload("talk.mkv", title="Holiday")

    def titles(**query: Any) -> list[str]:
        return [item["title"] for item in client.get(API, params=query).json()["items"]]

    assert titles() == ["Holiday", "Interview 100%"]
    assert titles(search="VIEW") == ["Interview 100%"]
    assert titles(search="0%") == ["Interview 100%"]
    assert titles(search="_") == []
    assert titles(status="processing") == ["Holiday"]
    assert titles(status="ready") == ["Interview 100%"]
    assert titles(limit=1, offset=1) == ["Interview 100%"]

    summary = client.get(f"{API}/summary").json()
    assert (summary["projects"], summary["processing"]) == (2, 1)
    assert summary["video_ms"] == pytest.approx(8000, abs=200)
    assert summary["used_bytes"] > 0


def test_a_project_can_be_renamed(client: TestClient, upload: Upload) -> None:
    address = f"{API}/{upload().json()['id']}"
    assert client.patch(address, json={"title": "  New   name "}).json()["title"] == "New name"
    assert client.patch(address, json={"title": "   "}).status_code == 422


def test_an_upload_survives_a_stopped_queue(
    client: TestClient, upload: Upload, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The jobs are saved. The workers find them as soon as the queue is back."""

    def stopped(*_: object) -> None:
        raise QueueUnavailableError("The job queue is not running.")

    monkeypatch.setattr(dispatch_module, "dispatch", stopped)
    response = upload()
    assert (response.status_code, response.json()["status"]) == (201, "processing")


# A child process whose yt-dlp copies a local file instead of using the internet.
CHILD_WITHOUT_INTERNET = """
import shutil, sys
from pathlib import Path
import yt_dlp

class Downloader:
    def __init__(self, options):
        self.options = options
    def __enter__(self):
        return self
    def __exit__(self, *_):
        pass
    def extract_info(self, address, download):
        return {{"title": "Video from YouTube"}}
    def process_ie_result(self, info, download):
        folder = Path(self.options["outtmpl"]["default"]).parent
        shutil.copy({video!r}, folder / "video.mp4")

yt_dlp.YoutubeDL = Downloader
from clipforge.jobs import child
sys.exit(child.main())
"""


@pytest.fixture
def without_internet(
    sample: Sample, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    script = tmp_path / "child_without_internet.py"
    script.write_text(
        CHILD_WITHOUT_INTERNET.format(video=str(sample("talk.mp4"))), encoding="utf-8"
    )
    monkeypatch.setattr(supervisor_module, "CHILD_COMMAND", [str(script)])
    yield


@pytest.mark.usefixtures("without_internet")
def test_a_pasted_link_becomes_a_project(
    client: TestClient, upload: Upload, work: Callable[[], int]
) -> None:
    response = client.post(f"{API}/import-link", json={"url": LINK, "rights_confirmed": True})
    assert response.status_code == 202
    project = response.json()
    assert (project["title"], project["source_type"]) == (LINK, "youtube")
    assert project["steps"][0]["stage"] == "download"

    assert work() == 4
    project = client.get(f"{API}/{project['id']}").json()
    assert (project["title"], project["status"]) == ("Video from YouTube", "ready")
    with session_scope() as session:
        assert session.scalars(select(Project)).one().rights_confirmed_at is not None

    # The same video again, once by another form of its link and once as a file.
    other = {"url": "https://youtu.be/dQw4w9WgXcQ", "rights_confirmed": True}
    assert _code(client.post(f"{API}/import-link", json=other)) == "duplicate_video"
    assert _code(upload()) == "duplicate_video"


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        ({"url": "https://www.youtube.com/playlist?list=PL1"}, 422, "playlist_link"),
        ({"url": "https://www.youtube.com/@someone"}, 422, "channel_link"),
        ({"url": "https://example.com/video.mp4"}, 422, "not_youtube"),
        ({"url": LINK, "rights_confirmed": False}, 422, "validation_failed"),
        ({"url": LINK, "max_height": 99}, 422, "validation_failed"),
    ],
)
def test_other_links_create_nothing(
    client: TestClient, body: dict[str, Any], status: int, code: str
) -> None:
    response = client.post(f"{API}/import-link", json={"rights_confirmed": True, **body})
    assert (response.status_code, _code(response)) == (status, code)
    with session_scope() as session:
        assert session.scalar(select(func.count()).select_from(Project)) == 0


def test_links_can_be_switched_off(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLIPFORGE_YOUTUBE_LINKS_ENABLED", "false")
    get_settings.cache_clear()
    assert client.get(f"{API}/source-options").json()["youtube_links_enabled"] is False
    response = client.post(f"{API}/import-link", json={"url": LINK, "rights_confirmed": True})
    assert (response.status_code, _code(response)) == (403, "links_disabled")


def test_the_queue_shows_the_steps_of_projects(client: TestClient, upload: Upload) -> None:
    upload()
    query = {"only_projects": True, "status": ["pending", "processing"]}
    jobs = client.get("/api/v1/jobs", params=query).json()
    assert jobs["total"] == 3
    assert {job["project_title"] for job in jobs["items"]} == {"talk"}
    assert {job["label"] for job in jobs["items"]} == {
        "Choose a picture",
        "Extract the sound",
        "Make the preview",
    }
