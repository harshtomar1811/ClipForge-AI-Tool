import uuid
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from clipforge.api.export_schema import SCHEMA_FILE, current_schema
from clipforge.api.v1 import jobs as jobs_api
from clipforge.core.errors import QueueUnavailableError

SELF_TEST = "/api/v1/jobs/self-test"


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[uuid.UUID, str]]:
    """Replaces the queue, and remembers what would have been sent."""
    messages: list[tuple[uuid.UUID, str]] = []
    monkeypatch.setattr(
        jobs_api, "dispatch", lambda job_id, queue: messages.append((job_id, queue))
    )
    return messages


def test_health(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.headers["x-request-id"]


def test_the_system_report_lists_every_part(client: TestClient) -> None:
    report = client.get("/api/v1/system").json()
    ids = {check["id"] for check in report["checks"]}
    assert ids == {
        *("gpu", "ffmpeg", "speech", "language_model"),
        *("queue", "database", "disk", "computer"),
    }
    assert all(check["fix"] for check in report["checks"] if check["status"] == "error")


def test_a_self_test_is_accepted_and_queued(
    client: TestClient, sent: list[tuple[uuid.UUID, str]]
) -> None:
    response = client.post(SELF_TEST, json={"queue": "gpu", "duration_seconds": 5})
    assert response.status_code == 202
    job = response.json()
    assert (job["status"], job["queue"], job["progress"]) == ("pending", "gpu", 0.0)
    assert sent == [(uuid.UUID(job["id"]), "gpu")]
    assert client.get(f"/api/v1/jobs/{job['id']}").json() == job


def test_jobs_are_listed_newest_first_in_pages(
    client: TestClient, sent: list[tuple[uuid.UUID, str]]
) -> None:
    ids = [client.post(SELF_TEST, json={}).json()["id"] for _ in range(3)]
    page = client.get("/api/v1/jobs", params={"limit": 2}).json()
    assert page["total"] == 3
    assert [job["id"] for job in page["items"]] == [ids[2], ids[1]]
    assert client.get("/api/v1/jobs", params={"stage": "render"}).json()["total"] == 0


def test_a_waiting_job_can_be_cancelled_twice_without_harm(
    client: TestClient, sent: list[tuple[uuid.UUID, str]]
) -> None:
    job_id = client.post(SELF_TEST, json={}).json()["id"]
    for _ in range(2):
        response = client.post(f"/api/v1/jobs/{job_id}/cancel")
        assert (response.status_code, response.json()["status"]) == (200, "cancelled")


def test_without_a_queue_the_job_is_failed_with_a_clear_message(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unavailable(job_id: uuid.UUID, queue: str) -> None:
        raise QueueUnavailableError("The job queue is not running.")

    monkeypatch.setattr(jobs_api, "dispatch", unavailable)
    response = client.post(SELF_TEST, json={})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "queue_unavailable"
    job = client.get("/api/v1/jobs").json()["items"][0]
    assert (job["status"], job["error_code"]) == ("failed", "queue_unavailable")


@pytest.mark.parametrize(
    ("send", "status", "code"),
    [
        (lambda c: c.get(f"/api/v1/jobs/{uuid.uuid4()}"), 404, "not_found"),
        (lambda c: c.get("/api/v1/nothing"), 404, "not_found"),
        (lambda c: c.get("/api/v1/jobs/not-an-id"), 422, "validation_failed"),
        (lambda c: c.get("/api/v1/jobs?limit=1000"), 422, "validation_failed"),
        (lambda c: c.post(SELF_TEST, json={"duration_seconds": 0}), 422, "validation_failed"),
        (lambda c: c.post(SELF_TEST, json={"unknown": 1}), 422, "validation_failed"),
        (lambda c: c.delete("/api/v1/health"), 405, "method_not_allowed"),
    ],
)
def test_every_error_has_the_same_shape(
    client: TestClient, send: Callable[[TestClient], object], status: int, code: str
) -> None:
    response = send(client)
    assert response.status_code == status  # type: ignore[attr-defined]
    error = response.json()["error"]  # type: ignore[attr-defined]
    assert error["code"] == code
    assert error["message"]
    assert error["request_id"] == response.headers["x-request-id"]  # type: ignore[attr-defined]


def test_unexpected_errors_do_not_leak_details(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object, **__: object) -> None:
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(jobs_api.job_service, "list_jobs", broken)
    response = client.get("/api/v1/jobs")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "secret internal detail" not in response.text


def test_other_websites_cannot_change_anything(
    client: TestClient, sent: list[tuple[uuid.UUID, str]]
) -> None:
    response = client.post(SELF_TEST, json={}, headers={"Origin": "https://evil.example"})
    assert (response.status_code, response.json()["error"]["code"]) == (403, "origin_not_allowed")
    assert sent == []

    own_page = client.post(SELF_TEST, json={}, headers={"Origin": "http://127.0.0.1:5173"})
    assert own_page.status_code == 202


@pytest.mark.parametrize("host", ["evil.example", "192.168.1.5:8000", ""])
def test_other_host_names_are_refused(client: TestClient, host: str) -> None:
    response = client.get("/api/v1/health", headers={"Host": host})
    assert (response.status_code, response.json()["error"]["code"]) == (403, "host_not_allowed")


def test_the_schema_file_for_the_frontend_is_up_to_date() -> None:
    message = "Run: .\\clipforge types"
    assert SCHEMA_FILE.read_text(encoding="utf-8") == current_schema(), message
