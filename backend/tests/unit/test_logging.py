import json
import logging

import pytest

from clipforge.core.logging import HIDDEN, JsonFormatter, redact, relay_child_line, request_id_var


@pytest.mark.parametrize(
    "text",
    [
        "Authorization: Bearer ya29.very-secret",
        "postgresql://clipforge:very-secret@localhost/db",
        "https://example.com/callback?code=very-secret&state=1",
        "refresh_token=very-secret",
    ],
)
def test_secrets_in_text_are_hidden(text: str) -> None:
    assert "very-secret" not in redact(text)


def test_secrets_are_hidden_by_field_name_at_any_depth() -> None:
    data = {"account": {"access_token": "abc", "name": "Harsh"}, "items": [{"password": "x"}]}
    assert redact(data) == {
        "account": {"access_token": HIDDEN, "name": "Harsh"},
        "items": [{"password": HIDDEN}],
    }


def test_json_lines_carry_extra_fields_and_the_request_id() -> None:
    record = logging.makeLogRecord(
        {"name": "test", "levelname": "INFO", "msg": "Saved %s", "args": ("clip",), "api_key": "x"}
    )
    token = request_id_var.set("request-1")
    try:
        entry = json.loads(JsonFormatter().format(record))
    finally:
        request_id_var.reset(token)
    assert entry["message"] == "Saved clip"
    assert entry["request_id"] == "request-1"
    assert entry["api_key"] == HIDDEN


def test_child_lines_keep_their_level_and_fields(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    logger = logging.getLogger("test.relay")
    line = json.dumps({"level": "ERROR", "message": "No memory", "job_id": "7", "name": "clash"})
    relay_child_line(logger, line)
    relay_child_line(logger, "plain text from a library")

    first, second = caplog.records
    assert (first.levelname, first.getMessage()) == ("ERROR", "No memory")
    assert first.__dict__["job_id"] == "7"
    assert second.getMessage() == "Stage output: plain text from a library"
