"""The editor: words and waves, drafts, versions, and small pictures."""

import uuid
from typing import Any

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from clipforge.core.config import Settings
from clipforge.db.models import Clip, ClipVersion, Job, Shot
from clipforge.db.session import session_scope
from clipforge.engines.edit.types import EditPlan
from media.bakery import FIRST, SECOND, Work

pytestmark = pytest.mark.usefixtures("sent")

EDIT = f"/api/v1/clips/{FIRST}"


def _save(
    client: TestClient, revision: int, editor: str = "tab", **changes: Any
) -> tuple[int, dict[str, Any]]:
    parts = changes.pop("parts", None)
    choices = {**client.get(EDIT).json()["choices"], **changes}
    body = {"choices": choices, "revision": revision, "editor": editor, "parts": parts}
    response = client.put(f"{EDIT}/draft", json=body)
    return response.status_code, response.json()


def _plan(client: TestClient, **changes: Any) -> dict[str, Any]:
    choices = {**client.get(EDIT).json()["choices"], **changes}
    response = client.post(f"{EDIT}/plan", json=choices)
    assert response.status_code == 200, response.text
    return dict(response.json())


# The surroundings of a clip


def test_the_timeline_shows_what_is_around_a_clip(client: TestClient, project: str) -> None:
    with session_scope() as session:
        session.add(Shot(project_id=uuid.UUID(project), position=9, start_ms=9_000, end_ms=12_000))
    timeline = client.get(f"{EDIT}/timeline").json()
    # The clip goes from 0.5 to 8 seconds, and the whole video has 12.
    assert (timeline["start_ms"], timeline["end_ms"], timeline["video_ms"]) == (0, 12_000, 12_000)
    (sentence,) = timeline["sentences"]
    assert sentence["speaker"] == "Speaker A"
    assert [w["text"] for w in sentence["words"]][:3] == ["So", "um,", "we"]
    assert sentence["words"][1]["filler"] == "sound"
    assert timeline["camera_cuts"] == [9_000]
    peaks, step = timeline["peaks"], timeline["step_ms"]
    assert len(peaks) == pytest.approx(12_000 / step, abs=3)
    # Loud while somebody speaks, and nearly silent in between.
    assert peaks[5_000 // step] >= 15
    assert max(peaks[1_500 // step : 2_500 // step]) <= 1

    short = client.get(f"{EDIT}/timeline", params={"around_seconds": 1}).json()
    assert (short["start_ms"], short["end_ms"]) == (0, 9_000)


def test_the_plan_tells_the_preview_what_to_draw(client: TestClient, project: str) -> None:
    plan = _plan(client)
    assert plan["pieces"][0]["at_ms"] == 0
    for a, b in zip(plan["pieces"], plan["pieces"][1:], strict=False):
        assert b["start_ms"] > a["end_ms"]
        assert b["at_ms"] == pytest.approx(a["at_ms"] + a["end_ms"] - a["start_ms"])
    last = plan["pieces"][-1]
    assert last["at_ms"] + last["end_ms"] - last["start_ms"] == pytest.approx(plan["length_ms"])
    words = [w["text"] for line in plan["captions"] for row in line["rows"] for w in row]
    assert words == ["SO", "WE", "LOST", "412", "LOAVES", "BASICALLY", "IN", "ONE", "DAY"]
    assert plan["style"]["font"] == "poppins"
    assert plan["headline"]["rows"] == ['Why: "412" loaves?']
    assert plan["headline"]["end_ms"] == 3_000
    assert [part["layout"] for part in plan["parts"]] == ["single"]


def test_trimming_and_deleting_words(client: TestClient, project: str) -> None:
    before = _plan(client)
    shorter = _plan(client, start_ms=3_350, end_ms=7_500)
    assert (shorter["start_ms"], shorter["end_ms"]) == (3_350, 7_500)
    assert shorter["captions"][0]["rows"][0][0]["text"] == "WE"
    # "basically" goes, and its neighbours stay.
    cut = _plan(client, removed=[{"start_ms": 5_500, "end_ms": 6_100}])
    own = next(c for c in cut["cuts"] if c["kind"] == "own")
    assert (own["text"], own["is_on"]) == ("basically", True)
    assert before["length_ms"] - cut["length_ms"] == pytest.approx(600, abs=80)
    assert "BASICALLY" not in str(cut["captions"])
    # Longer than what was framed: the new pieces show the whole picture.
    longer = _plan(client, start_ms=0, end_ms=9_000)
    assert [part["layout"] for part in longer["parts"]] == ["fit", "single", "fit"]


def test_your_look_is_only_for_this_clip(client: TestClient, project: str) -> None:
    style = _plan(client)["style"]
    mine = _plan(client, look={**style, "size": 0.03, "font": "baloo", "uppercase": False})
    assert (mine["style"]["size"], mine["style"]["font"]) == (0.03, "baloo")
    assert mine["headline"]["font"] == "baloo"
    assert "loaves" in str(mine["captions"])
    # Without captions there is no look either.
    assert _plan(client, look=style, captions=None)["style"] is None
    other = client.post(f"/api/v1/clips/{SECOND}/plan", json={"captions": "bold"}).json()
    assert other["style"]["font"] == "poppins"


def test_a_clip_outside_of_the_video_is_refused(client: TestClient, project: str) -> None:
    choices = client.get(EDIT).json()["choices"]
    outside = client.post(f"{EDIT}/plan", json={**choices, "start_ms": 11_500, "end_ms": 99_000})
    assert (outside.status_code, "one second" in outside.text) == (400, True)
    longest = _plan(client, end_ms=99_000)
    assert longest["end_ms"] == 12_000


# Drafts


def test_a_draft_is_there_again_after_a_reload(client: TestClient, project: str) -> None:
    new = client.get(EDIT).json()
    assert (new["revision"], new["saved_at"]) == (0, None)
    assert (new["choices"]["start_ms"], new["choices"]["end_ms"]) == (500, 8_000)
    assert new["headlines"] == ['Why: "412" loaves?', "They lost all loaves"]
    assert (new["framed_start_ms"], new["framed_end_ms"], new["video_ms"]) == (500, 8_000, 12_000)

    assert _save(client, 0, headline="One")[1]["revision"] == 1
    assert _save(client, 1, headline="Two", start_ms=700)[1]["revision"] == 2
    again = client.get(EDIT).json()
    assert (again["choices"]["headline"], again["revision"]) == ("Two", 2)
    assert again["versions"] == []  # Saving by itself makes no versions.

    # Lists show the clip as it is now.
    (first, _) = client.get(f"/api/v1/projects/{project}/clips").json()
    assert (first["start_ms"], first["is_edited"]) == (700, True)


def test_a_second_tab_cannot_overwrite_the_first_one(client: TestClient, project: str) -> None:
    _save(client, 0, "one", headline="First tab")
    status, answer = _save(client, 0, "two", headline="Second tab")
    assert (status, answer["error"]["code"]) == (409, "edit_conflict")
    assert answer["error"]["details"] == {"revision": 1}
    assert client.get(EDIT).json()["choices"]["headline"] == "First tab"
    # You decided for the second one. It knows the newest number now.
    assert _save(client, 1, "two", headline="Second tab")[0] == 200
    assert _save(client, 1, "one", headline="First tab again")[0] == 409


def test_a_page_may_repeat_its_own_save(client: TestClient, project: str) -> None:
    """The answer got lost, or the page was closed while it waited for one."""
    _save(client, 0, "one", headline="a")
    assert _save(client, 0, "one", headline="ab")[1]["revision"] == 2
    assert client.get(EDIT).json()["choices"]["headline"] == "ab"
    # The same choices from another page are no conflict.
    assert _save(client, 0, "two", headline="ab")[0] == 200


def test_an_export_uses_the_draft(client: TestClient, work: Work, project: str) -> None:
    _save(client, 0, start_ms=3_350, headline="Trimmed")
    render = client.post(f"{EDIT}/render", json={}).json()
    assert work() == 1
    render = client.get(f"/api/v1/renders/{render['id']}").json()
    assert render["status"] == "completed", render["error_message"]
    assert render["duration_ms"] == pytest.approx(_plan(client)["length_ms"], abs=40)
    edit = client.get(EDIT).json()
    assert [(v["number"], v["is_exported"]) for v in edit["versions"]] == [(1, True)]
    summary = client.get("/api/v1/projects/summary").json()
    assert (summary["clips"], summary["exports"]) == (2, 1)
    assert summary["used_bytes"] > render["size_bytes"]


def test_going_back_to_an_old_version(client: TestClient, project: str) -> None:
    choices = client.get(EDIT).json()["choices"]
    client.post(f"{EDIT}/versions", json={**choices, "headline": "Old"})
    _save(client, 0, headline="New")
    old = client.get(f"{EDIT}/versions/1").json()
    assert (old["choices"]["headline"], old["is_exported"]) == ("Old", False)
    assert client.get(f"{EDIT}/versions/7").status_code == 404

    # A version from before clips could be trimmed still knows its borders.
    with session_scope() as session:
        version = session.scalars(select(ClipVersion)).one()
        version.choices = {**version.choices, "start_ms": None, "end_ms": None}
        session.get_one(Clip, FIRST).end_ms = 10_000
    old = client.get(f"{EDIT}/versions/1").json()
    assert (old["choices"]["start_ms"], old["choices"]["end_ms"]) == (500, 8_000)


# The vertical frame


def test_undo_brings_an_old_layout_back(client: TestClient, project: str) -> None:
    def layouts() -> list[tuple[int, int, str, bool]]:
        parts = _plan(client)["parts"]
        with session_scope() as session:
            rows = {p.start_ms: p.is_manual for p in session.get_one(Clip, FIRST).crop_parts}
        return [(p["start_ms"], p["end_ms"], p["layout"], rows[p["start_ms"]]) for p in parts]

    before = _plan(client)["parts"]
    with session_scope() as session:
        part_id = session.get_one(Clip, FIRST).crop_parts[0].id
    # The file with the faces is not part of this test, so only the rows change here.
    with session_scope() as session:
        part = session.get_one(Clip, FIRST).crop_parts[0]
        assert part.id == part_id
        part.layout, part.windows, part.reason, part.is_manual = "fit", [], "manual", True
    assert layouts() == [(500, 8_000, "fit", True)]
    old = [{**part, "is_manual": False, "is_checked": False} for part in before]
    assert _save(client, 0, parts=old)[0] == 200
    assert layouts() == [(500, 8_000, "single", False)]

    gap = [{**old[0], "end_ms": 4_000}, {**old[0], "start_ms": 5_000}]
    assert _save(client, 1, parts=gap)[0] == 409
    assert layouts() == [(500, 8_000, "single", False)]
    wrong = [{**old[0], "layout": "split"}]
    assert _save(client, 1, parts=wrong)[0] == 422


def test_a_longer_clip_is_framed_completely(client: TestClient, project: str) -> None:
    _save(client, 0, start_ms=100, end_ms=11_000)
    assert client.post(f"{EDIT}/reframe").status_code == 202
    with session_scope() as session:
        clip = session.get_one(Clip, FIRST)
        assert (clip.start_ms, clip.end_ms) == (100, 11_000)
        job = session.scalars(select(Job).where(Job.stage == "framing")).one()
        assert (job.params["start_ms"], job.params["end_ms"]) == (100, 11_000)
    assert client.get(EDIT).json()["choices"]["start_ms"] == 100


# Lists and pictures


def _picture(client: TestClient, address: str) -> Any:
    response = client.get(address)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "image/jpeg"
    return cv2.imdecode(np.frombuffer(response.content, np.uint8), cv2.IMREAD_COLOR)


def test_every_clip_has_a_small_vertical_picture(client: TestClient, project: str) -> None:
    (first, second) = client.get(f"/api/v1/projects/{project}/clips").json()
    assert _picture(client, first["picture"]).shape == (480, 270, 3)
    assert first["picture"] != second["picture"]
    _save(client, 0, start_ms=3_000)
    # Another moment has another address, so no browser shows an old picture.
    changed = client.get(f"/api/v1/projects/{project}/clips").json()[0]["picture"]
    assert changed != first["picture"]

    moment = _picture(client, f"/api/v1/projects/{project}/picture?time_ms=2000")
    assert moment.shape[1] == 480
    late = client.get(f"/api/v1/projects/{project}/picture?time_ms=9999999")
    assert late.status_code == 404


def test_the_dashboard_lists_clips_of_all_projects(client: TestClient, project: str) -> None:
    clips = client.get("/api/v1/clips").json()
    assert {clip["id"] for clip in clips} == {str(FIRST), str(SECOND)}
    _save(client, 0, end_ms=7_000)
    newest = client.get("/api/v1/clips", params={"limit": 1}).json()
    assert [(c["id"], c["length_ms"], c["project_title"]) for c in newest] == [
        (str(FIRST), 6_500, "bakery")
    ]
    assert newest[0]["render"] is None


def test_captions_have_fonts_colours_and_limits(client: TestClient) -> None:
    options = client.get("/api/v1/caption-options").json()
    assert [font["label"] for font in options["fonts"]] == ["Poppins", "Baloo", "Mukta"]
    for font in options["fonts"]:
        file = client.get(font["address"])
        assert (file.status_code, file.headers["content-type"]) == (200, "font/ttf")
        assert len(file.content) > 50_000
        assert 0.8 < font["ascent"] < 1.6
    assert options["size"] == {"smallest": 0.02, "largest": 0.09}
    assert {"name": "White", "value": "#FFFFFF"} in options["colours"]
    assert client.get("/api/v1/fonts/../../.env").status_code == 404
    assert client.get("/api/v1/fonts/arial").status_code == 404


def test_old_versions_can_still_be_read(client: TestClient, project: str) -> None:
    """Choices and plans from Task 6 know nothing about trimming and looks."""
    choices = client.get(EDIT).json()["choices"]
    client.post(f"{EDIT}/versions", json=choices)
    with session_scope() as session:
        version = session.scalars(select(ClipVersion)).one()
        new = ("start_ms", "end_ms", "removed", "look")
        version.choices = {k: v for k, v in version.choices.items() if k not in new}
        assert EditPlan.model_validate(version.plan).start_ms == 500
    edit = client.get(EDIT).json()
    assert (edit["choices"]["start_ms"], edit["choices"]["removed"]) == (500, [])


def test_nothing_is_left_when_a_clip_is_removed(
    client: TestClient, settings: Settings, project: str
) -> None:
    _save(client, 0, headline="x")
    assert client.delete(f"/api/v1/projects/{project}").status_code == 204
    assert client.get("/api/v1/clips").json() == []


def test_a_project_knows_how_many_clips_you_accepted(client: TestClient, project: str) -> None:
    assert client.get(f"/api/v1/projects/{project}").json()["clips"] == 2
    assert client.get("/api/v1/projects").json()["items"][0]["clips"] == 2
