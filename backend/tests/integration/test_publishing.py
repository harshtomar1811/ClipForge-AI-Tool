"""Publishing, against a stand-in that behaves as badly as real platforms can."""

import hashlib
import json
import logging
import subprocess
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import make_url, select, text, update

from clipforge.core import config
from clipforge.core.config import Settings
from clipforge.core.logging import configure_logging
from clipforge.db.models import Post, SocialAccount, SocialLogin, SourceType
from clipforge.db.session import get_session_factory, session_scope
from clipforge.jobs.publisher import Publisher
from clipforge.services import accounts as account_service
from clipforge.services import posts as post_service
from clipforge.services import publishing as publishing_module
from clipforge.services.publishing import Publishing
from clipforge.social import tiktok
from clipforge.storage.files import Storage
from social import studio
from social.fake_platforms import (
    META,
    PAGE_TOKEN,
    PERSON_TOKEN,
    TIKTOK,
    FakePlatforms,
    run_fake_platforms,
)
from social.studio import API, TEXT, Clock, approve, connect, work_until_done, write_post

SECRETS = (META["client_secret"], TIKTOK["client_secret"], PAGE_TOKEN, PERSON_TOKEN)
BOTH = pytest.mark.parametrize("platform", ["instagram", "tiktok"])


@pytest.fixture(scope="session")
def video(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return studio.make_clip(tmp_path_factory.mktemp("finished"))


@pytest.fixture
def fake(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakePlatforms]:
    with run_fake_platforms() as platforms:
        monkeypatch.setenv("CLIPFORGE_SOCIAL_TEST_SERVER", platforms.url)
        monkeypatch.setenv("CLIPFORGE_META_APP_ID", META["client_id"])
        monkeypatch.setenv("CLIPFORGE_META_APP_SECRET", META["client_secret"])
        monkeypatch.setenv("CLIPFORGE_TIKTOK_CLIENT_KEY", TIKTOK["client_key"])
        monkeypatch.setenv("CLIPFORGE_TIKTOK_CLIENT_SECRET", TIKTOK["client_secret"])
        config.get_settings.cache_clear()
        # Several pieces, although the test video is small.
        monkeypatch.setattr(tiktok, "PIECE_BYTES", 100_000)
        yield platforms


@pytest.fixture
def keys(fake: FakePlatforms) -> Settings:
    return config.get_settings()


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock(datetime.now(UTC).replace(microsecond=0))
    for module in (publishing_module, post_service, account_service):
        monkeypatch.setattr(module, "utc_now", clock)
    monkeypatch.setattr(tiktok, "_now", clock)
    return clock


Go = Callable[[str], dict[str, Any]]


@pytest.fixture
def go(client: TestClient, keys: Settings, video: Path) -> Go:
    """Connect an account, write a post and approve it for now."""

    def _go(platform: str, **changes: Any) -> dict[str, Any]:
        account = connect(client, platform)
        render = studio.add_render(keys, video)
        return approve(client, write_post(client, platform, render, account, **changes))

    return _go


@pytest.fixture
def finish(client: TestClient, keys: Settings, clock: Clock) -> Callable[..., dict[str, Any]]:
    def _finish(post: dict[str, Any], **options: Any) -> dict[str, Any]:
        def read() -> dict[str, Any]:
            return dict(client.get(f"{API}/posts/{post['id']}").json())

        return work_until_done(keys, clock, read, **options)

    return _finish


def _error(answer: Any, status: int = 400) -> str:
    assert answer.status_code == status, answer.text
    return str(answer.json()["error"]["message"])


# Connecting


@BOTH
def test_an_account_is_connected_and_its_keys_stay_secret(
    client: TestClient, keys: Settings, fake: FakePlatforms, platform: str
) -> None:
    account_id = connect(client, platform)
    (account,) = client.get(f"{API}/accounts").json()
    assert (account["name"], account["display_name"]) == ("harsh.clips", "Harsh Clips")
    assert (account["problem"], account["verified_at"]) == ("", None)

    # The database file holds no readable key.
    raw = b""
    if database_file := make_url(keys.resolved_database_url).database:
        names = (database_file, f"{database_file}-wal")
        raw = b"".join(Path(name).read_bytes() for name in names if Path(name).is_file())
    with session_scope() as session:
        raw += "".join(map(str, session.execute(select(SocialAccount.__table__)).one())).encode()
    for secret in (*SECRETS, fake.access, fake.refresh):
        assert secret.encode() not in raw
    # The keys are there nevertheless: they work.
    state = client.post(f"{API}/accounts/{account_id}/check").json()
    if platform == "tiktok":
        # An app that TikTok has not checked can only post for you alone.
        assert state["privacy_options"] == ["SELF_ONLY"]
        assert (state["duets_off"], state["longest_ms"]) == (True, 600_000)
    else:
        assert (state["used"], state["limit"]) == (0, 100)


def test_a_sign_in_can_be_finished_only_once_and_only_by_us(
    client: TestClient, fake: FakePlatforms, clock: Clock
) -> None:
    callback = f"{API}/oauth/tiktok/callback"
    # Somebody sends you a link with a code of their own account.
    answer = client.get(callback, params={"code": "tiktok-code", "state": "invented"})
    assert "too old or was used before" in answer.text
    assert fake.count("/oauth/token/") == 0

    connect(client, "tiktok")
    with session_scope() as session:
        assert session.query(SocialLogin).count() == 0

    # Begun, but finished eleven minutes later, and for another platform.
    for wait, place in ((11, callback), (0, f"{API}/oauth/instagram/callback")):
        address = client.post(f"{API}/accounts/tiktok/connect").json()["address"]
        state = address.split("state=")[1].split("&")[0]
        clock.forward(minutes=wait)
        answer = client.get(place, params={"code": "tiktok-code", "state": state})
        assert "too old or was used before" in answer.text


def test_cancelling_the_sign_in_is_explained(client: TestClient, fake: FakePlatforms) -> None:
    answer = client.get(
        f"{API}/oauth/instagram/callback", params={"error": "<script>alert(1)</script>"}
    )
    assert "nothing was allowed" in answer.text
    assert "<script" not in answer.text
    assert "default-src 'none'" in answer.headers["content-security-policy"]


def test_missing_instagram_accounts_and_permissions_are_explained(
    client: TestClient, fake: FakePlatforms
) -> None:
    def sign_in() -> str:
        address = client.post(f"{API}/accounts/instagram/connect").json()["address"]
        state = address.split("state=")[1].split("&")[0]
        query = {"code": "meta-code", "state": state}
        return client.get(f"{API}/oauth/instagram/callback", params=query).text

    fake.has_instagram = False
    assert "professional account" in sign_in()
    fake.permissions = ("instagram_basic",)
    assert "permission to publish" in sign_in()
    assert client.get(f"{API}/accounts").json() == []


def test_platforms_say_what_is_missing(client: TestClient) -> None:
    platforms = {entry["name"]: entry for entry in client.get(f"{API}/platforms").json()}
    assert platforms["instagram"]["missing"] == [
        "CLIPFORGE_META_APP_ID",
        "CLIPFORGE_META_APP_SECRET",
    ]
    assert platforms["instagram"]["redirect"].startswith("http://localhost:8000/")
    assert platforms["tiktok"]["is_limited"]
    message = _error(client.post(f"{API}/accounts/instagram/connect"))
    assert "CLIPFORGE_META_APP_ID" in message
    # YouTube forbids an app that downloads its videos to upload through its interface.
    assert not platforms["youtube"]["can_connect"]
    assert "you upload them yourself" in _error(client.post(f"{API}/accounts/youtube/connect"))


def test_disconnecting_forgets_and_revokes(
    client: TestClient, keys: Settings, fake: FakePlatforms, video: Path
) -> None:
    account = connect(client, "tiktok")
    post = write_post(client, "tiktok", studio.add_render(keys, video), account)
    later = (datetime.now(UTC) + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S")
    approve(client, post, local_time=later)
    answer = client.delete(f"{API}/accounts/{account}").json()
    assert answer == {"is_revoked": True, "changed_posts": 1}
    assert fake.is_revoked
    with session_scope() as session:
        assert session.query(SocialAccount).count() == 0
    post = client.get(f"{API}/posts/{post['id']}").json()
    assert (post["status"], post["due_at"], post["account_name"]) == ("draft", None, "harsh.clips")
    # It does not silently become a post that you upload yourself.
    assert post["problems"] == ["This account is not connected any more. Choose another one."]


def test_disconnecting_works_without_the_internet(client: TestClient, fake: FakePlatforms) -> None:
    account = connect(client, "instagram")
    fake.fail_next("me/permissions", "cut")
    assert client.delete(f"{API}/accounts/{account}").json()["is_revoked"] is False
    assert client.get(f"{API}/accounts").json() == []


# Publishing


@BOTH
def test_a_post_is_published_once(
    client: TestClient, keys: Settings, fake: FakePlatforms, go: Go, finish: Any, platform: str
) -> None:
    post = finish(go(platform))
    assert (post["status"], post["problem"]) == ("published", "")
    (public,) = fake.published
    assert public.text == TEXT
    assert len(fake.uploads) == 1
    assert [event["text"] for event in post["events"]] == [
        "You approved this post.",
        "The upload has begun.",
        "The post is published.",
    ]
    if platform == "instagram":
        assert post["link"] == f"https://www.instagram.com/reel/{public.post_id}/"
        assert public.wish["share_to_feed"] == "true"
    else:
        assert public.wish["privacy_level"] == "SELF_ONLY"
        # Everything that you did not switch on is off.
        assert public.wish["disable_comment"] and public.wish["disable_duet"]
        assert not public.wish["brand_content_toggle"]
        # What arrived is exactly your file.
        path = Storage(keys.data_dir).root / "projects"
        (file,) = path.glob("*/exports/*.mp4")
        assert bytes(public.data) == file.read_bytes()
    assert list((keys.data_dir / "tmp" / "posts").glob("*")) == []
    # A stand-in proves nothing about the real platform.
    assert client.get(f"{API}/accounts").json()[0]["verified_at"] is None
    # Nothing happens afterwards.
    assert Publishing(keys).find_due() == []


INSTAGRAM_STEPS = [
    "content_publishing_limit",
    "17841/media",
    "ig-api-upload",
    "media_publish",
    "?look",
]
TIKTOK_STEPS = ["creator_info", "video/init", "/upload/", "status/fetch"]
STEPS = [("instagram", step) for step in INSTAGRAM_STEPS] + [
    ("tiktok", step) for step in TIKTOK_STEPS
]


@pytest.mark.parametrize("how", ["cut", "lose"])
@pytest.mark.parametrize("times", [1, 3])
@pytest.mark.parametrize(("platform", "step"), STEPS)
def test_no_lost_connection_makes_a_second_post(
    fake: FakePlatforms, go: Go, finish: Any, platform: str, step: str, how: str, times: int
) -> None:
    """Before or after any single request: at the end, there is exactly one post."""
    post = go(platform)
    if step == "?look":
        # The address of a container is only its number.
        step = next(iter(fake.uploads), "/v27.0/") if fake.uploads else "/v27.0/"
    for _ in range(times):
        is_upload = "upload" in step and how == "lose"
        fake.fail_next(f"after /{step.strip('/')}" if is_upload else step, how)
        if is_upload:
            fake.troubles[-1] = ("after ", "lose")
    post = finish(post)
    assert post["status"] == "published", post["events"]
    assert len(fake.published) == 1
    # It really happened. A lost answer is often not repeated, because the work was done.
    assert len(fake.troubles) < times
    if how == "cut":
        assert fake.troubles == []


@BOTH
@pytest.mark.parametrize("part", [0.0, 0.3, 0.999])
def test_a_broken_upload_goes_on_where_it_stopped(
    fake: FakePlatforms, go: Go, finish: Any, platform: str, part: float
) -> None:
    fake.cut_after = max(1, int(part * 300_000))
    post = finish(go(platform))
    assert post["status"] == "published"
    assert len(fake.uploads) == 1
    (public,) = fake.published
    assert len(public.data) == public.size
    # The video is whole, without a missing or doubled piece.
    assert public.data[4:8] == b"ftyp"


class _Killed(BaseException):
    """The power is gone. No line of code runs after this."""


@BOTH
def test_a_crash_at_any_moment_never_makes_a_second_post(
    client: TestClient,
    keys: Settings,
    fake: FakePlatforms,
    video: Path,
    clock: Clock,
    finish: Any,
    platform: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account = connect(client, platform)
    original = Publishing._save
    crashes = 0
    for moment in range(1, 40):
        for is_after in (False, True):
            fake.uploads.clear()
            saves = 0

            def save(self: Publishing, *values: Any, **named: Any) -> None:
                nonlocal saves
                saves += 1
                if saves == moment and not is_after:  # noqa: B023
                    raise _Killed
                original(self, *values, **named)
                if saves == moment:  # noqa: B023
                    raise _Killed

            post = write_post(client, platform, studio.add_render(keys, video), account)
            post = approve(client, post)
            monkeypatch.setattr(Publishing, "_save", save)
            was_killed = False
            for _ in range(12):
                try:
                    publishing = Publishing(keys)
                    for post_id in publishing.find_due():
                        publishing.run(post_id)
                except _Killed:
                    was_killed = True
                    break
                clock.forward(seconds=20)
            monkeypatch.setattr(Publishing, "_save", original)
            if was_killed:
                crashes += 1
                # The next start of ClipForge.
                clock.forward(seconds=30)
                Publishing(keys).recover()
            post = finish(post)
            assert post["status"] == "published", (moment, is_after, post["events"])
            assert len(fake.published) == 1, (moment, is_after)
            if not was_killed:
                assert crashes >= 10
                return
    raise AssertionError("The post needs more steps than this test tries.")


@BOTH
def test_two_workers_cannot_take_the_same_post(
    keys: Settings, fake: FakePlatforms, go: Go, finish: Any, clock: Clock, platform: str
) -> None:
    post = go(platform)
    fake.slow_seconds = 0.02
    start = threading.Barrier(4)

    def run() -> None:
        publishing = Publishing(keys)
        start.wait()
        publishing.run(uuid.UUID(post["id"]))

    threads = [threading.Thread(target=run) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(fake.uploads) == 1
    assert finish(post)["status"] == "published"
    assert len(fake.published) == 1


def test_a_sleeping_worker_loses_its_post(
    keys: Settings, fake: FakePlatforms, go: Go, finish: Any, clock: Clock
) -> None:
    """The laptop sleeps between "ready" and "publish". Another worker is faster."""
    post = go("instagram")
    real = Publishing._release

    def slow(self: Publishing, work: Any) -> bool:
        Publishing._release = real  # type: ignore[method-assign]
        clock.forward(minutes=6)
        other = Publishing(keys)
        for post_id in other.find_due():
            other.run(post_id)
        assert len(fake.published) == 1
        return real(self, work)

    Publishing._release = slow  # type: ignore[method-assign]
    try:
        assert finish(post)["status"] == "published"
    finally:
        Publishing._release = real  # type: ignore[method-assign]
    assert fake.count("media_publish") == 1


@pytest.fixture
def half(fake: FakePlatforms, keys: Settings, go: Go, clock: Clock) -> dict[str, Any]:
    """A post for TikTok whose connection broke in the middle of the video."""
    fake.cut_after = 150_000
    post = go("tiktok")
    publishing = Publishing(keys)
    publishing.run(publishing.find_due()[0])
    (upload,) = fake.uploads.values()
    assert not upload.is_complete
    return post


@pytest.mark.parametrize("is_abrupt", [False, True], ids=["says no", "hangs up"])
def test_an_expired_place_is_replaced(
    fake: FakePlatforms, finish: Any, clock: Clock, half: dict[str, Any], is_abrupt: bool
) -> None:
    """TikTok's address for the upload ends after an hour. Half a video cannot be public.

    If TikTok hangs up while we are sending, Windows never shows us why. So ClipForge must
    not need the answer "expired".
    """
    (old,) = fake.uploads.values()
    old.is_expired, fake.is_abrupt = True, is_abrupt
    began = clock.now
    assert finish(half, rounds=100)["status"] == "published"
    # Not before the old address had certainly ended.
    assert timedelta(minutes=75) <= clock.now - began < timedelta(minutes=90)
    assert not old.is_published
    assert (len(fake.uploads), len(fake.published)) == (2, 1)


def test_after_a_long_sleep_nothing_goes_to_the_old_place(
    keys: Settings, fake: FakePlatforms, finish: Any, clock: Clock, half: dict[str, Any]
) -> None:
    """You closed the laptop in the middle of the upload and open it three hours later."""
    (old,) = fake.uploads.values()
    old.is_expired = True
    pieces = fake.count(f"/upload/{old.id}")
    clock.forward(hours=3)
    assert finish(half, rounds=5)["status"] == "published"
    assert fake.count(f"/upload/{old.id}") == pieces
    assert (len(fake.uploads), len(fake.published)) == (2, 1)


def test_a_late_count_is_no_reason_to_start_again(
    keys: Settings, fake: FakePlatforms, go: Go, finish: Any, clock: Clock, video: Path
) -> None:
    """The video is public, but its last answer got lost, and TikTok still counts too few
    bytes and refuses more. Whoever believes that publishes the same clip twice."""
    post = go("tiktok")
    fake.cut_after, fake.late_counts = video.stat().st_size, 6
    publishing = Publishing(keys)
    publishing.run(publishing.find_due()[0])
    (upload,) = fake.uploads.values()
    assert upload.is_published
    upload.is_expired = True
    assert finish(post, rounds=100)["status"] == "published"
    assert (len(fake.uploads), len(fake.published)) == (1, 1)


def test_an_upload_that_never_works_ends_after_a_day(
    client: TestClient, fake: FakePlatforms, keys: Settings, clock: Clock, half: dict[str, Any]
) -> None:
    for _ in range(40):
        for upload in fake.uploads.values():
            upload.is_expired = True
        clock.forward(minutes=45)
        publishing = Publishing(keys)
        for post_id in publishing.find_due():
            fake.cut_after = 150_000
            publishing.run(post_id)
    post = client.get(f"{API}/posts/{half['id']}").json()
    assert (post["status"], post["problem_code"]) == ("failed", "too_long")
    assert "nothing was posted" in post["problem"]
    # About one for each hour, not one for each minute.
    assert 10 < len(fake.uploads) < 25
    assert not fake.published


def test_a_container_that_expired_is_replaced(
    fake: FakePlatforms, keys: Settings, go: Go, finish: Any, clock: Clock
) -> None:
    fake.busy_looks = 1_000
    post = go("instagram")
    publishing = Publishing(keys)
    publishing.run(publishing.find_due()[0])
    (old,) = fake.uploads.values()
    old.is_expired, fake.busy_looks = True, 1
    assert finish(post)["status"] == "published"
    assert (len(fake.uploads), len(fake.published)) == (2, 1)


def test_no_answer_for_a_day_is_your_decision(
    client: TestClient, fake: FakePlatforms, go: Go, finish: Any, clock: Clock
) -> None:
    fake.busy_looks = 100_000
    post = finish(go("tiktok"), rounds=1_600)
    assert post["status"] == "unclear"
    assert "Open TikTok and look" in post["problem"]
    assert len(fake.uploads) == 1
    # It is there: then the post is finished. It is not: then you can approve it again.
    address = f"{API}/posts/{post['id']}/finish"
    assert client.post(address, json={"exists": False}).json()["status"] == "draft"
    assert _error(client.post(address, json={"exists": True}), 409)


def test_a_lost_sign_in_after_the_upload_is_unclear(
    client: TestClient, fake: FakePlatforms, keys: Settings, go: Go, finish: Any
) -> None:
    fake.busy_looks = 3
    post = go("tiktok")
    publishing = Publishing(keys)
    publishing.run(publishing.find_due()[0])
    fake.is_revoked = True
    post = finish(post)
    # The video could be public, so ClipForge does not claim that it failed.
    assert post["status"] == "unclear"
    assert client.get(f"{API}/accounts").json()[0]["problem"]


# When a platform says no


@pytest.mark.parametrize(
    ("platform", "place", "how", "words", "trouble"),
    [
        ("instagram", "media_publish", "limit", "no more posts today", "limit"),
        ("instagram", "17841/media", "spam", "looks like spam", "refused"),
        ("instagram", "17841/media", "sign_in", "sign in again", "reconnect"),
        ("tiktok", "video/init", "spam_risk_too_many_posts", "Too many posts", "limit"),
        ("tiktok", "video/init", "scope_not_authorized", "permission", "reconnect"),
        ("tiktok", "video/init", "spam_risk_user_banned_from_posting", "not allow", "refused"),
    ],
)
def test_a_refusal_is_explained_and_not_repeated(
    fake: FakePlatforms,
    go: Go,
    finish: Any,
    platform: str,
    place: str,
    how: str,
    words: str,
    trouble: str,
) -> None:
    fake.fail_next(place, how)
    post = finish(go(platform))
    assert (post["status"], post["trouble"]) == ("failed", trouble)
    assert words in post["problem"]
    assert fake.published == []
    assert fake.count(place) == 1


def test_a_used_up_limit_stops_before_the_upload(fake: FakePlatforms, go: Go, finish: Any) -> None:
    fake.used_posts = 100
    post = finish(go("instagram"))
    assert (post["status"], post["trouble"]) == ("failed", "limit")
    assert "allows 100 posts in 24 hours" in post["problem"]
    assert fake.uploads == {}


def test_a_public_tiktok_account_is_explained(fake: FakePlatforms, go: Go, finish: Any) -> None:
    fake.is_private = False
    post = finish(go("tiktok"))
    assert (post["status"], post["trouble"]) == ("failed", "setup")
    assert "Private account" in post["problem"]


def test_a_video_that_cannot_be_processed(
    fake: FakePlatforms, keys: Settings, go: Go, finish: Any, clock: Clock
) -> None:
    fake.busy_looks = 5
    post = go("instagram")
    publishing = Publishing(keys)
    publishing.run(publishing.find_due()[0])
    next(iter(fake.uploads.values())).failure = "2207026"
    post = finish(post)
    assert (post["status"], post["problem_code"]) == ("failed", "2207026")
    assert "format" in post["problem"]


def test_a_dead_platform_is_asked_four_times(fake: FakePlatforms, go: Go, finish: Any) -> None:
    post = go("tiktok")
    for _ in range(50):
        fake.fail_next("creator_info", "internal_error")
    post = finish(post)
    assert (post["status"], post["trouble"]) == ("failed", "temporary")
    # Once at the sign-in, then the first try and three more.
    assert fake.count("creator_info") - 1 == 4


def test_old_keys_are_replaced_and_saved(
    client: TestClient, fake: FakePlatforms, go: Go, finish: Any, clock: Clock
) -> None:
    post = go("tiktok")
    clock.forward(minutes=5)
    with session_scope() as session:
        before = session.query(SocialAccount).one().tokens
    # The key of TikTok ends after a day. The second key can be used only once.
    old, clock.now = clock.now, clock.now + timedelta(hours=25)
    with session_scope() as session:
        session.execute(update(Post).values(due_at=clock.now))
    assert finish(post)["status"] == "published"
    assert (fake.refreshes, fake.access) == (1, "act.1")
    with session_scope() as session:
        account = session.query(SocialAccount).one()
        assert account.tokens != before
        assert account.tokens_number == 2
    assert old < clock.now


def test_worker_and_web_server_renew_a_key_at_the_same_moment(
    client: TestClient,
    keys: Settings,
    fake: FakePlatforms,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both know the same second key. TikTok takes it once, and refuses it afterwards."""
    account_id = uuid.UUID(connect(client, "tiktok"))
    clock.forward(hours=25)
    real = tiktok.TikTok.refresh

    def slower(self: tiktok.TikTok, tokens: Any) -> Any:
        monkeypatch.setattr(tiktok.TikTok, "refresh", real)
        # The other process gets the new keys first. Its lock is not our lock.
        monkeypatch.setattr(account_service, "_refreshing", threading.Lock())
        with get_session_factory()() as other:
            account_service.open_tokens(other, keys, account_service.get_account(other, account_id))
        return real(self, tokens)

    monkeypatch.setattr(tiktok.TikTok, "refresh", slower)
    with get_session_factory()() as session:
        account = account_service.get_account(session, account_id)
        tokens = account_service.open_tokens(session, keys, account)
    assert tokens.access == fake.access == "act.1"
    assert client.get(f"{API}/accounts").json()[0]["problem"] == ""


def test_a_key_that_ends_early_is_replaced_once(fake: FakePlatforms, go: Go, finish: Any) -> None:
    post = go("tiktok")
    fake.access = "act.somebody-changed-it"
    assert finish(post)["status"] == "published"
    assert fake.refreshes == 1


def test_many_threads_refresh_only_once(
    client: TestClient, keys: Settings, fake: FakePlatforms, clock: Clock
) -> None:
    account = connect(client, "tiktok")
    clock.forward(hours=25)
    answers = []
    threads = [
        threading.Thread(
            target=lambda: answers.append(client.post(f"{API}/accounts/{account}/check"))
        )
        for _ in range(5)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert [answer.status_code for answer in answers] == [200] * 5
    assert fake.refreshes == 1


# Your approval, and the time


def test_nothing_is_sent_without_approval(
    client: TestClient, keys: Settings, fake: FakePlatforms, video: Path, clock: Clock
) -> None:
    account = connect(client, "instagram")
    asked = len(fake.requests)
    post = write_post(client, "instagram", studio.add_render(keys, video), account)
    clock.forward(days=3)
    assert Publishing(keys).find_due() == []

    # You looked at the old text, but another tab changed it.
    changed = {
        "platform": "instagram",
        "render_id": post["render"]["id"],
        "account_id": account,
        "text": "Something else",
    }
    assert client.put(f"{API}/posts/{post['id']}", json=changed).status_code == 200
    wish = {"content": post["content"], "time_zone": "Asia/Kolkata"}
    message = _error(client.post(f"{API}/posts/{post['id']}/approve", json=wish), 409)
    assert "changed in another tab" in message

    # Even a change in the database after your approval stops the post.
    approve(client, client.get(f"{API}/posts/{post['id']}").json())
    with session_scope() as session:
        session.execute(update(Post).values(text="Buy my coins"))
    publishing = Publishing(keys)
    for post_id in publishing.find_due():
        publishing.run(post_id)
    post = client.get(f"{API}/posts/{post['id']}").json()
    assert (post["status"], post["problem"]) == (
        "failed",
        "This post is not what you approved. Look at it again.",
    )
    assert len(fake.requests) == asked


def test_eight_in_the_evening_in_india(
    client: TestClient, keys: Settings, fake: FakePlatforms, video: Path, clock: Clock, finish: Any
) -> None:
    clock.now = datetime(2027, 1, 5, 6, 0, tzinfo=UTC)
    account = connect(client, "instagram")
    post = write_post(client, "instagram", studio.add_render(keys, video), account)
    for zone in ("Asia/Kolkata", "Asia/Calcutta"):
        planned = approve(client, post, local_time="2027-01-05T20:00:00", time_zone=zone)
        assert planned["due_at"] == "2027-01-05T14:30:00Z"
        assert planned["time_zone"] == zone
        client.post(f"{API}/posts/{post['id']}/take-back")
    approve(client, post, local_time="2027-01-05T20:00:00")
    with session_scope() as session:
        # As it stands in the table, without our own type in between.
        stored = session.execute(text("SELECT due_at FROM posts")).scalar_one()
    if isinstance(stored, str):
        assert stored.startswith("2027-01-05 14:30:00")
    else:
        assert stored == datetime(2027, 1, 5, 14, 30, tzinfo=UTC)

    clock.now = datetime(2027, 1, 5, 14, 29, 59, tzinfo=UTC)
    assert Publishing(keys).find_due() == []
    clock.forward(seconds=1)
    assert finish(post)["status"] == "published"


@pytest.mark.parametrize(
    ("local", "zone", "words"),
    [
        ("2027-01-05T10:00:00", "Asia/Kolkata", "already over"),
        ("2027-03-28T02:30:00", "Europe/Berlin", "does not exist"),
        ("2030-01-01T10:00:00", "Asia/Kolkata", "one year"),
        ("2027-01-06T10:00:00", "Asia/Atlantis", "not known"),
        ("2027-01-06T10:00:00", "../../etc/passwd", "not known"),
        ("2027-01-06T10:00:00Z", "Asia/Kolkata", "without a zone"),
    ],
)
def test_impossible_times_are_refused(
    client: TestClient,
    settings: Settings,
    video: Path,
    clock: Clock,
    local: str,
    zone: str,
    words: str,
) -> None:
    clock.now = datetime(2027, 1, 5, 6, 0, tzinfo=UTC)
    post = write_post(client, "youtube", studio.add_render(settings, video), None, title="Loaves")
    wish = {"content": post["content"], "local_time": local, "time_zone": zone}
    assert words in _error(client.post(f"{API}/posts/{post['id']}/approve", json=wish))


def test_a_missed_post_waits_for_you(
    client: TestClient, keys: Settings, fake: FakePlatforms, go: Go, clock: Clock
) -> None:
    post = go("instagram")
    clock.forward(minutes=16)  # The laptop was asleep.
    assert Publishing(keys).find_due() == []
    post = client.get(f"{API}/posts/{post['id']}").json()
    assert post["status"] == "missed"
    assert fake.uploads == {}
    # Now you can approve it again, or take it back.
    assert approve(client, post)["status"] == "planned"


def test_a_planned_post_can_be_taken_back_until_it_begins(
    client: TestClient, keys: Settings, fake: FakePlatforms, go: Go
) -> None:
    post = go("instagram")
    address = f"{API}/posts/{post['id']}"
    assert "Take the post back" in _error(
        client.put(address, json={"platform": "instagram", "render_id": post["render"]["id"]}), 409
    )
    assert client.post(f"{address}/take-back").json()["status"] == "draft"
    assert Publishing(keys).find_due() == []
    approve(client, post)
    publishing = Publishing(keys)
    publishing.run(publishing.find_due()[0])
    assert "already begun" in _error(client.post(f"{address}/take-back"), 409)
    assert "on its way" in _error(client.delete(address), 409)


def test_a_planned_video_cannot_be_deleted(client: TestClient, fake: FakePlatforms, go: Go) -> None:
    post = go("instagram")
    render = post["render"]
    for address in (f"{API}/renders/{render['id']}", f"{API}/projects/{render['project_id']}"):
        assert "planned for Instagram" in _error(client.delete(address), 409)
    client.post(f"{API}/posts/{post['id']}/take-back")
    assert client.delete(f"{API}/renders/{render['id']}").status_code == 204
    post = client.get(f"{API}/posts/{post['id']}").json()
    assert post["render"] is None
    assert "video was deleted" in post["problems"][0]


def test_videos_from_a_link_need_your_word(
    client: TestClient, settings: Settings, video: Path
) -> None:
    render = studio.add_render(settings, video, source=SourceType.YOUTUBE)
    post = write_post(client, "youtube", render, None, title="Loaves")
    assert post["needs_rights"]
    wish = {"content": post["content"], "time_zone": "UTC"}
    address = f"{API}/posts/{post['id']}/approve"
    assert "own this video" in _error(client.post(address, json=wish))
    assert client.post(address, json={**wish, "rights_confirmed": True}).status_code == 200


# Posts that you upload yourself


def test_a_post_for_youtube_is_ready_to_upload(
    client: TestClient, settings: Settings, video: Path, clock: Clock
) -> None:
    render = studio.add_render(settings, video)
    post = write_post(client, "youtube", render, None, title="412 रोटियाँ क्यों?", text="Bakery\n#a")
    assert (post["by_hand"], post["problems"]) == (True, [])
    tomorrow = (clock.now + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S")
    approve(client, post, local_time=tomorrow, time_zone="UTC")
    clock.forward(days=1, minutes=40)
    # Being late does not matter here: nobody sends anything.
    assert Publishing(settings).find_due() == []
    post = client.get(f"{API}/posts/{post['id']}").json()
    assert post["status"] == "your_turn"
    text = client.get(f"{API}/posts/{post['id']}/text")
    assert text.content.decode("utf-8-sig") == "412 रोटियाँ क्यों?\n\nBakery\n#a\n"
    assert client.get(f"{API}/renders/{render}/file").content == video.read_bytes()

    address = f"{API}/posts/{post['id']}/finish"
    for link in ("javascript:alert(1)", "http://example.com", "youtu.be/abc"):
        assert client.post(address, json={"link": link}).status_code == 422
    done = client.post(address, json={"link": "https://youtu.be/abc"}).json()
    assert (done["status"], done["link"]) == ("published", "https://youtu.be/abc")


def test_problems_are_found_before_you_approve(
    client: TestClient, settings: Settings, video: Path, fake: FakePlatforms
) -> None:
    render = studio.add_render(settings, video, width=2160, height=3840)
    account = connect(client, "instagram")
    post = write_post(client, "instagram", render, account, text="#a " * 31)
    assert post["problems"] == [
        "Too many hashtags: 31 of 30.",
        "This file is in 4K. Instagram takes at most 1,920 pixels in width. Export the clip in "
        "Full HD.",
    ]
    wish = {"content": post["content"], "time_zone": "UTC"}
    assert _error(client.post(f"{API}/posts/{post['id']}/approve", json=wish))
    account = connect(client, "tiktok")
    post = write_post(client, "tiktok", render, account, options={})
    assert post["problems"] == ["Choose who can see the post."]
    options = {"privacy": "SELF_ONLY", "is_paid_partnership": True}
    post = write_post(client, "tiktok", render, account, options=options)
    assert "paid partnerships" in post["problems"][0]


def test_the_same_video_twice_is_a_warning(
    client: TestClient, keys: Settings, video: Path, fake: FakePlatforms, finish: Any
) -> None:
    account, render = connect(client, "instagram"), studio.add_render(keys, video)
    finish(approve(client, write_post(client, "instagram", render, account)))
    again = write_post(client, "instagram", render, account)
    assert again["warnings"] == ["You already posted this video there."]


# The worker, and the logs


def test_the_clock_of_the_worker_publishes_by_itself(
    client: TestClient, keys: Settings, fake: FakePlatforms, go: Go, monkeypatch: Any
) -> None:
    monkeypatch.setattr(publishing_module, "FIRST_LOOKS", timedelta(seconds=0.1))
    post = go("instagram")
    publisher = Publisher(keys, interval=0.05)
    publisher.start()
    try:
        end = time.monotonic() + 20
        while time.monotonic() < end:
            if client.get(f"{API}/posts/{post['id']}").json()["status"] == "published":
                break
            time.sleep(0.05)
    finally:
        publisher.stop()
    assert len(fake.published) == 1


def test_closing_clipforge_pauses_an_upload(
    client: TestClient, keys: Settings, fake: FakePlatforms, go: Go, finish: Any
) -> None:
    fake.slow_seconds = 0.03
    post = go("tiktok")
    publisher = Publisher(keys, interval=0.02)
    publisher.start()
    end = time.monotonic() + 10
    while time.monotonic() < end and not any(u.data for u in fake.uploads.values()):
        time.sleep(0.01)
    publisher.stop()
    time.sleep(0.5)
    now = client.get(f"{API}/posts/{post['id']}").json()
    assert now["status"] == "publishing"
    fake.slow_seconds = 0
    assert finish(post)["status"] == "published"
    assert (len(fake.uploads), len(fake.published)) == (1, 1)


@BOTH
def test_no_secret_reaches_a_log_or_the_browser(
    client: TestClient,
    keys: Settings,
    fake: FakePlatforms,
    go: Go,
    finish: Any,
    platform: str,
    capsys: Any,
) -> None:
    root = logging.getLogger()
    before = root.handlers[:], root.level
    configure_logging(keys.model_copy(update={"log_level": "DEBUG"}), "test")
    try:
        post = go(platform)
        for step in ("17841/media", "video/init", "upload", "media_publish", "status/fetch"):
            fake.fail_next(step, "cut")
        post = finish(post)
        fake.is_revoked = True
        answers = [
            client.get(f"{API}/{path}").text
            for path in ("accounts", "posts", f"posts/{post['id']}", "platforms", "system")
        ]
        account = json.loads(answers[0])[0]["id"]
        answers.append(client.post(f"{API}/accounts/{account}/check").text)
    finally:
        for handler in root.handlers:
            handler.close()
        root.handlers[:], root.level = before
    logs = (keys.log_dir / "test.jsonl").read_text(encoding="utf-8") + capsys.readouterr().err
    assert "did not answer" in logs
    hidden = (*SECRETS, fake.access, fake.refresh, "very-secret-upload-token", "meta-code")
    for shown in (logs, *answers):
        for secret in (*hidden, "tiktok-code", "EAAShortLived"):
            assert secret not in shown


def test_the_copy_for_instagram_is_the_same_video(
    fake: FakePlatforms, go: Go, finish: Any, video: Path, tmp_path: Path
) -> None:
    finish(go("instagram"))
    (public,) = fake.published
    sent = tmp_path / "sent.mp4"
    sent.write_bytes(public.data)
    assert b"elst" not in public.data[:20_000]
    assert public.data.index(b"moov") < public.data.index(b"mdat")

    def packets(path: Path) -> str:
        command = ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v", "-c", "copy"]
        made = subprocess.run([*command, "-f", "h264", "-"], capture_output=True, check=True)
        return hashlib.sha256(made.stdout).hexdigest()

    assert packets(sent) == packets(video)
    # Sound and picture still fit together.
    assert abs(_second_beep_ms(sent) - _second_beep_ms(video)) < 2


def _second_beep_ms(path: Path) -> float:
    command = ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a", "-f", "f32le", "-ac", "1"]
    made = subprocess.run([*command, "-ar", "48000", "-"], capture_output=True, check=True)
    sound = np.abs(np.frombuffer(made.stdout, "<f4"))
    return 500 + float(np.argmax(sound[24_000:] > 0.1)) / 48
