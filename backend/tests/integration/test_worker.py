"""The complete road: queue, real worker process, child process, database."""

import subprocess
import sys
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from clipforge.core import config
from clipforge.core.config import Settings
from clipforge.core.errors import QueueUnavailableError
from clipforge.core.processes import kill_process_tree
from clipforge.db.models import Job, JobQueue, JobStatus
from clipforge.db.session import session_scope
from clipforge.jobs import presence
from clipforge.jobs.dispatch import dispatch
from clipforge.services import jobs
from social import studio
from social.fake_platforms import TIKTOK, run_fake_platforms

pytestmark = [pytest.mark.redis, pytest.mark.usefixtures("redis", "database")]


@pytest.fixture
def start_worker(settings: Settings) -> Iterator[Callable[[str], subprocess.Popen[bytes]]]:
    started: list[subprocess.Popen[bytes]] = []

    def _start(queue: str) -> subprocess.Popen[bytes]:
        process = subprocess.Popen([sys.executable, "-m", "clipforge.jobs.worker", queue])
        started.append(process)
        return process

    yield _start
    for process in started:
        kill_process_tree(process.pid)
        process.wait(timeout=5)


def _create(queue: JobQueue, seconds: float) -> uuid.UUID:
    with session_scope() as session:
        job, _ = jobs.create_job(
            session,
            stage="self_test",
            queue=queue,
            params={"duration_seconds": seconds},
            stage_key=uuid.uuid4().hex,
            max_attempts=3,
        )
    return job.id


def _wait_for(job_id: uuid.UUID, condition: Callable[[Job], bool], seconds: float = 30) -> Job:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        with session_scope() as session:
            job = jobs.get_job(session, job_id)
        if condition(job):
            return job
        time.sleep(0.1)
    raise AssertionError(f"The job stayed at {job.status}, {job.progress:.0%}: {job.message}")


@pytest.mark.parametrize("queue", list(JobQueue))
def test_each_worker_finishes_a_job(
    queue: JobQueue, start_worker: Callable[[str], object], settings: Settings
) -> None:
    start_worker(queue)
    job_id = _create(queue, seconds=1)
    dispatch(job_id, queue)
    job = _wait_for(job_id, lambda job: job.status == JobStatus.COMPLETED)
    assert (job.progress, job.attempt) == (1.0, 1)
    with presence.redis_client(settings) as client:
        assert list(presence.find_workers(client)) == [queue]


@pytest.mark.usefixtures("speech_models")
def test_an_upload_is_prepared_by_the_workers(
    start_worker: Callable[[str], object], client: TestClient, sample: Callable[[str], Path]
) -> None:
    for queue in JobQueue:
        start_worker(queue)
    data = sample("two_voices.mp4").read_bytes()
    project = client.post(
        "/api/v1/projects/upload", params={"file_name": "talk.mp4"}, content=data
    ).json()
    end = time.monotonic() + 60
    while project["status"] == "processing" and time.monotonic() < end:
        time.sleep(0.2)
        project = client.get(f"/api/v1/projects/{project['id']}").json()
    assert project["status"] == "ready", project
    # Original, sound, preview, picture, words, transcript and camera cuts.
    assert len(project["assets"]) == 7


def test_a_killed_worker_loses_nothing(
    start_worker: Callable[[str], subprocess.Popen[bytes]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLIPFORGE_JOB_STALE_AFTER_SECONDS", "2")
    first = start_worker("cpu")
    job_id = _create(JobQueue.CPU, seconds=3)
    dispatch(job_id, JobQueue.CPU)
    _wait_for(job_id, lambda job: job.progress > 0.2)

    first.kill()  # Only the worker, as a crash would. Its child must stop itself.
    first.wait(timeout=5)
    start_worker("cpu")
    job = _wait_for(job_id, lambda job: job.status == JobStatus.COMPLETED)
    assert job.attempt == 2


def test_a_job_saved_while_redis_was_empty_still_runs(
    start_worker: Callable[[str], object],
) -> None:
    job_id = _create(JobQueue.CPU, seconds=1)  # Never sent to the queue.
    start_worker("cpu")
    _wait_for(job_id, lambda job: job.status == JobStatus.COMPLETED)


def test_a_stopped_redis_gives_a_clear_error_quickly(monkeypatch: pytest.MonkeyPatch) -> None:
    from clipforge.core.config import get_settings

    monkeypatch.setenv("CLIPFORGE_REDIS_URL", "redis://127.0.0.1:1/0")
    get_settings.cache_clear()
    started = time.monotonic()
    with pytest.raises(QueueUnavailableError, match="not running"):
        dispatch(uuid.uuid4(), "cpu")
    assert time.monotonic() - started < 3


def test_a_worker_publishes_planned_posts_and_survives_being_killed(
    start_worker: Callable[[str], subprocess.Popen[bytes]],
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The power goes off in the middle of an upload. The next start finishes the post."""
    with run_fake_platforms() as platforms:
        monkeypatch.setenv("CLIPFORGE_SOCIAL_TEST_SERVER", platforms.url)
        monkeypatch.setenv("CLIPFORGE_TIKTOK_CLIENT_KEY", TIKTOK["client_key"])
        monkeypatch.setenv("CLIPFORGE_TIKTOK_CLIENT_SECRET", TIKTOK["client_secret"])
        config.get_settings.cache_clear()
        settings = config.get_settings()
        render = studio.add_render(settings, studio.make_clip(tmp_path))
        account = studio.connect(client, "tiktok")
        # Slow enough to be interrupted: about ten seconds.
        platforms.slow_seconds = 1.0
        worker = start_worker("cpu")
        post = studio.write_post(client, "tiktok", render, account)
        studio.approve(client, post)

        def wait(condition: Callable[[], bool], seconds: float) -> None:
            end = time.monotonic() + seconds
            while not condition():
                assert time.monotonic() < end, client.get(f"/api/v1/posts/{post['id']}").text
                time.sleep(0.1)

        wait(lambda: any(upload.data for upload in platforms.uploads.values()), 30)
        kill_process_tree(worker.pid)
        assert client.get(f"/api/v1/posts/{post['id']}").json()["status"] == "publishing"
        assert platforms.published == []
        platforms.slow_seconds = 0

        time.sleep(10)  # A real start takes longer than this.
        start_worker("cpu")
        address = f"/api/v1/posts/{post['id']}"
        wait(lambda: client.get(address).json()["status"] == "published", 60)
        assert (len(platforms.uploads), len(platforms.published)) == (1, 1)
