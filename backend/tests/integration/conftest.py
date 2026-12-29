"""The project "bakery.mp4" for tests of edits and exports. See media/bakery.py."""

import uuid

import pytest
from fastapi.testclient import TestClient

from clipforge.core.config import Settings
from clipforge.db.session import session_scope
from clipforge.jobs import dispatch as dispatch_module
from clipforge.jobs.supervisor import Supervisor
from clipforge.services import pipeline, projects, views
from media import bakery


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    messages: list[uuid.UUID] = []
    monkeypatch.setattr(dispatch_module, "dispatch", lambda job_id, _: messages.append(job_id))
    steps = tuple(step for step in pipeline.STEPS if step.stage not in pipeline.SPEECH_STAGES)
    for module in (pipeline, projects, views):
        monkeypatch.setattr(module, "STEPS", steps)
    return messages


@pytest.fixture
def work(settings: Settings, sent: list[uuid.UUID]) -> bakery.Work:
    def _work() -> int:
        done = 0
        while sent:
            Supervisor(settings).run(sent.pop(0))
            done += 1
        return done

    return _work


@pytest.fixture(scope="session")
def film(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    return bakery.make_film(tmp_path_factory.mktemp("film"))


@pytest.fixture
def project(client: TestClient, work: bakery.Work, film: bytes) -> str:
    response = client.post(
        "/api/v1/projects/upload",
        params={"file_name": "bakery.mp4"},
        content=film,
        headers={"content-type": "application/octet-stream"},
    )
    project_id = response.json()["id"]
    assert work() == 4
    with session_scope() as session:
        bakery.add_clips(session, uuid.UUID(project_id))
    return str(project_id)
