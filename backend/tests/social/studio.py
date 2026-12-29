"""A finished clip and connected accounts, for tests of publishing."""

import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import requests
from fastapi.testclient import TestClient

from clipforge.core.config import Settings
from clipforge.db.models import Clip, ClipVersion, Project, Render, SourceType
from clipforge.db.session import session_scope
from clipforge.engines.media.tools import Tools, ffmpeg
from clipforge.services.publishing import Publishing
from clipforge.storage.files import Storage

API = "/api/v1"
TEXT = "Why 412 loaves? #baking"


def make_clip(folder: Path, seconds: float = 5) -> Path:
    """A vertical video like a real export, but small, with a beep each second."""
    path = folder / "finished.mp4"
    beeps = "aevalsrc='0.5*sin(2*PI*1000*t)*lt(mod(t,1),0.1)':s=48000"
    ffmpeg(
        Tools(),
        [
            *("-f", "lavfi", "-i", "testsrc2=s=270x480:r=25", "-f", "lavfi", "-i", beeps),
            *("-t", str(seconds), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-bf", "2"),
            *("-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(path)),
        ],
    )
    return path


def add_render(
    settings: Settings, video: Path, *, source: SourceType = SourceType.UPLOAD, **changes: Any
) -> str:
    """A project with one clip and one finished export of it."""
    storage, project_id, render_id = Storage(settings.data_dir), uuid.uuid4(), uuid.uuid4()
    path = storage.export_path(project_id, render_id)
    path.parent.mkdir(parents=True)
    path.write_bytes(video.read_bytes())
    clip_id, version_id = uuid.uuid4(), uuid.uuid4()
    with session_scope() as session:
        session.add(
            Project(id=project_id, title="Bakery", source_type=source, source_name="bakery.mp4")
        )
        session.flush()
        session.add(
            Clip(
                id=clip_id, project_id=project_id, title="Why 412 loaves?", start_ms=0, end_ms=5_000
            )
        )
        session.flush()
        session.add(ClipVersion(id=version_id, clip_id=clip_id, number=1))
        session.flush()
        values = {
            "width": 1080,
            "height": 1920,
            "frame_rate_num": 25,
            "frame_rate_den": 1,
            "duration_ms": 5_000,
            "size_bytes": path.stat().st_size,
            "path": storage.relative(path),
            **changes,
        }
        session.add(
            Render(id=render_id, clip_id=clip_id, version_id=version_id, quality="fast", **values)
        )
    return str(render_id)


def connect(client: TestClient, platform: str) -> str:
    """Sign in like a person: follow the platform's page back to ClipForge."""
    answer = client.post(f"{API}/accounts/{platform}/connect")
    assert answer.status_code == 200, answer.text
    page = requests.get(answer.json()["address"], allow_redirects=False, timeout=5)
    back = urlsplit(page.headers["Location"])
    host = {"instagram": "localhost", "tiktok": "127.0.0.1"}[platform]
    assert (back.scheme, back.netloc) == ("http", f"{host}:8000")
    query = {key: values[0] for key, values in parse_qs(back.query).items()}
    done = client.get(back.path, params=query, follow_redirects=False)
    assert done.status_code == 303, done.text
    assert done.headers["location"] == f"http://127.0.0.1:5173/accounts?connected={platform}"
    accounts = client.get(f"{API}/accounts").json()
    return str(next(entry["id"] for entry in accounts if entry["platform"] == platform))


def write_post(
    client: TestClient, platform: str, render: str, account: str | None, **changes: Any
) -> dict[str, Any]:
    options = changes.pop("options", {"privacy": "SELF_ONLY"} if platform == "tiktok" else {})
    values = {
        "platform": platform,
        "render_id": render,
        "account_id": account,
        "text": TEXT,
        "options": options,
        **changes,
    }
    answer = client.post(f"{API}/posts", json=values)
    assert answer.status_code == 201, answer.text
    return dict(answer.json())


def approve(client: TestClient, post: dict[str, Any], **changes: Any) -> dict[str, Any]:
    values = {"content": post["content"], "time_zone": "Asia/Kolkata", **changes}
    answer = client.post(f"{API}/posts/{post['id']}/approve", json=values)
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


class Clock:
    """A clock that tests can move."""

    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def forward(self, **duration: float) -> None:
        self.now += timedelta(**duration)


def work_until_done(
    settings: Settings, clock: Clock, read: Callable[[], dict[str, Any]], *, rounds: int = 60
) -> dict[str, Any]:
    """Do what the worker does, with a clock that never makes us wait."""
    for _ in range(rounds):
        publishing = Publishing(settings)
        for post_id in publishing.find_due():
            publishing.run(post_id)
        post = read()
        if post["status"] not in ("planned", "publishing"):
            return post
        clock.forward(minutes=1)
    raise AssertionError(f"Not finished: {post}")
