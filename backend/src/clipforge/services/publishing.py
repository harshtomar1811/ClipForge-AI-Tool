"""Publishes approved posts. Every post appears once, or you hear why it does not.

The connection can break at any moment, and the computer can be switched off. So each step
begins with a question to the platform: how far are you? Only the answer decides what
happens next. Starting again blindly could publish the same clip twice.

The order of a post:

    claim        one database update, which only one worker can win
    begin        the platform reserves a place; its ID is saved before anything else
    send         the bytes, from where the platform says they stopped
    wait         while the platform is busy, nobody holds the post
    release      Instagram publishes only after this word, and only once for each upload
"""

import logging
import uuid
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, CursorResult, and_, func, or_, select, update

from clipforge.core.config import Settings
from clipforge.core.errors import AppError
from clipforge.db.models import Post, PostStatus, SocialAccount
from clipforge.db.session import get_session_factory, session_scope
from clipforge.db.types import utc_now
from clipforge.engines.errors import EngineError
from clipforge.engines.media.tools import Tools
from clipforge.engines.render.share import make_share_copy
from clipforge.schemas.social import PostOptions
from clipforge.services import accounts, posts
from clipforge.social.registry import find_platform
from clipforge.social.rules import TITLES
from clipforge.social.types import (
    Content,
    Platform,
    PlatformName,
    PublishedPost,
    Remote,
    RemoteStage,
    SocialError,
    Tokens,
    Trouble,
    Upload,
    Video,
)
from clipforge.social.vault import Vault
from clipforge.storage.files import Storage, move_into_place

logger = logging.getLogger(__name__)

# A worker that did not write for this long is gone. Longer than any single request.
LOST_AFTER = timedelta(minutes=5)
# At the start of ClipForge, nobody else can be at work. So old claims end much sooner.
LOST_AT_START = timedelta(seconds=10)
# How often an upload says that it is alive.
BEAT_SECONDS = 2.0
# Breaks after the first, second and third failure.
BREAKS = (timedelta(seconds=30), timedelta(minutes=2), timedelta(minutes=10))
# When a place for an upload has ended, the last bytes that it took need a moment to be counted.
COUNTING_TIME = timedelta(minutes=15)
# Platforms throw unfinished uploads away after a day.
LONGEST_WAIT = timedelta(hours=24)
# Instagram asks for about one question a minute.
FIRST_LOOKS, LATER_LOOKS = timedelta(seconds=10), timedelta(minutes=1)


class ClaimLostError(Exception):
    """Another worker has this post now. Stop at once and change nothing."""


class StoppedError(Exception):
    """ClipForge is being closed."""


@dataclass(slots=True)
class Work:
    """A post while a worker holds it."""

    post_id: uuid.UUID
    claim: uuid.UUID
    platform: Platform
    account_id: uuid.UUID
    account: str
    tokens: Tokens
    content: Content
    upload: Upload | None
    upload_began_at: datetime | None
    began_at: datetime
    released_at: datetime | None
    sent_bytes: int
    failures: int

    @property
    def may_exist(self) -> bool:
        """Could the platform have published this post without telling us?"""
        is_sent = self.sent_bytes >= self.content.video.size_bytes
        return self.released_at is not None or (self.platform.publishes_by_itself and is_sent)

    @property
    def has_ended(self) -> bool:
        """Is the place for the video closed, so that nothing can arrive there any more?"""
        lasts, began = self.platform.upload_lasts, self.upload_began_at
        if lasts is None or began is None:
            return False
        return utc_now() - began >= lasts + COUNTING_TIME


class Publishing:
    def __init__(
        self, settings: Settings, *, should_stop: Callable[[], bool] = lambda: False
    ) -> None:
        self.settings = settings
        self._should_stop = should_stop
        self._vault = Vault(settings)
        self._storage = Storage(settings.data_dir)

    # Finding work

    def find_due(self) -> list[uuid.UUID]:
        """Posts that need a worker now. Also sorts out the ones that need you."""
        now = utc_now()
        too_late = now - timedelta(minutes=self.settings.post_grace_minutes)
        planned = Post.status == PostStatus.PLANNED
        with session_scope() as session:
            session.execute(
                update(Post)
                .where(planned, Post.account_id.is_(None), Post.due_at <= now)
                .values(status=PostStatus.YOUR_TURN, updated_at=now)
            )
            missed = session.scalars(
                select(Post).where(planned, Post.account_id.is_not(None), Post.due_at < too_late)
            ).all()
            for post in missed:
                text = "ClipForge was not running at this time."
                if posts.move(
                    session, post, [PostStatus.PLANNED], status=PostStatus.MISSED, problem=text
                ):
                    posts.add_event(session, post, text, is_problem=True)
                    logger.warning("A post was missed", extra={"post_id": str(post.id)})
            return list(session.scalars(select(Post.id).where(self._is_due(now))))

    def recover(self) -> None:
        """After a start: let go of posts that the last run could not finish."""
        now = utc_now()
        with session_scope() as session:
            session.execute(
                update(Post)
                .where(
                    Post.status == PostStatus.PUBLISHING,
                    Post.claim.is_not(None),
                    Post.claimed_at < now - LOST_AT_START,
                )
                .values(claim=None, next_at=now, updated_at=now)
            )
            busy = set(session.scalars(select(Post.id).where(Post.status == PostStatus.PUBLISHING)))
        self._storage.clean_post_copies(busy)

    @staticmethod
    def _is_due(now: datetime) -> ColumnElement[bool]:
        return and_(
            Post.account_id.is_not(None),
            or_(
                and_(Post.status == PostStatus.PLANNED, Post.due_at <= now),
                and_(
                    Post.status == PostStatus.PUBLISHING, Post.claim.is_(None), Post.next_at <= now
                ),
                # Its worker has died, or the computer was asleep.
                and_(Post.status == PostStatus.PUBLISHING, Post.claimed_at < now - LOST_AFTER),
            ),
        )

    def _claim(self, post_id: uuid.UUID) -> uuid.UUID | None:
        """Take a post. The database makes sure that only one worker gets it."""
        now, claim = utc_now(), uuid.uuid4()
        with session_scope() as session:
            result = session.execute(
                update(Post)
                .where(Post.id == post_id, self._is_due(now))
                .values(
                    claim=claim,
                    claimed_at=now,
                    status=PostStatus.PUBLISHING,
                    began_at=func.coalesce(Post.began_at, now),
                    next_at=None,
                    updated_at=now,
                )
            )
            assert isinstance(result, CursorResult)  # noqa: S101
            return claim if result.rowcount == 1 else None

    # One post

    def run(self, post_id: uuid.UUID) -> None:
        """Bring a post as far as possible, then let go of it."""
        claim = self._claim(post_id)
        if claim is None:
            return
        try:
            work = self._load(post_id, claim)
            if work is not None:
                self._advance(work)
        except ClaimLostError:
            logger.warning("Another worker took this post", extra={"post_id": str(post_id)})
        except StoppedError:
            self._save(post_id, claim, claim=None, next_at=utc_now())
        except Exception:
            # A mistake in ClipForge. The next look finds out how far the post came.
            logger.exception("Publishing stopped unexpectedly", extra={"post_id": str(post_id)})
            self._pause_after_mistake(post_id, claim)

    def _load(self, post_id: uuid.UUID, claim: uuid.UUID) -> Work | None:
        """Collect everything for the work. None: the post has already got its answer."""
        with session_scope() as session:
            post = posts.get_post(session, post_id)
            is_same = post.approved_content == posts.fingerprint(post)
            account, render = post.account, post.render
            video, problem = None, ""
            if post.approved_at is None or not is_same:
                # Can only happen if somebody changes the database from outside.
                problem = "This post is not what you approved. Look at it again."
            elif account is None or render is None or render.path is None:
                problem = "The account or the video of this post is gone."
            else:
                video = posts.read_video(self.settings, render)
            session.expunge_all()
        if video is None or account is None:
            self._end(post_id, claim, problem)
            return None
        try:
            platform = find_platform(self.settings, PlatformName(post.platform))
            with get_session_factory()() as session:
                current = accounts.get_account(session, account.id)
                tokens = accounts.open_tokens(session, self.settings, current)
            address = self._vault.open_text(post.upload_address) if post.upload_address else ""
            video = self._prepare(post, video)
        except (SocialError, AppError, EngineError) as error:
            self._handle_early(post, claim, error)
            return None
        assert post.began_at is not None  # noqa: S101 - set by the claim
        work = Work(
            post_id=post_id,
            claim=claim,
            platform=platform,
            account_id=account.id,
            account=account.external_id,
            tokens=tokens,
            content=Content(
                video=video,
                text=post.text,
                **PostOptions.model_validate(post.options).model_dump(),
            ),
            upload=Upload(post.upload_id, address) if post.upload_id else None,
            upload_began_at=post.upload_began_at,
            began_at=post.began_at,
            released_at=post.released_at,
            sent_bytes=post.sent_bytes,
            failures=post.failures,
        )
        if work.upload and not work.may_exist and post.total_bytes != video.size_bytes:
            # The copy had to be made again and is not the same, so the old half is useless.
            self._forget_upload(work)
        return work

    def _prepare(self, post: Post, video: Video) -> Video:
        if not video.path.is_file():
            raise AppError("The video file is missing. Export the clip again.")
        if video.path.stat().st_size != video.size_bytes:
            raise AppError("The video file is not the one you approved. Look at the post again.")
        if post.platform != PlatformName.INSTAGRAM:
            return video
        copy = self._storage.post_copy_path(post.id)
        if not copy.is_file():
            copy.parent.mkdir(parents=True, exist_ok=True)
            partial = copy.with_suffix(".part")
            make_share_copy(Tools.from_settings(self.settings), video.path, partial)
            move_into_place(partial, copy)
        return replace(video, path=copy, size_bytes=copy.stat().st_size)

    def _handle_early(
        self, post: Post, claim: uuid.UUID, error: SocialError | AppError | EngineError
    ) -> None:
        """A problem before we could talk to the platform about this post."""
        if not isinstance(error, SocialError):
            error = SocialError(Trouble.REFUSED, error.message)
        self._mark_account(post.account_id, error)
        if error.trouble == Trouble.TEMPORARY and post.failures < len(BREAKS):
            self._pause(post.id, claim, post.failures, error)
            return
        is_sent = post.total_bytes > 0 and post.sent_bytes >= post.total_bytes
        if post.released_at is not None or (
            post.platform == PlatformName.TIKTOK and post.upload_id and is_sent
        ):
            self._leave_unclear(post.id, claim, PlatformName(post.platform), error)
        else:
            self._end(post.id, claim, error.message, error)

    def _advance(self, work: Work) -> None:
        """Ask, act, and ask again, until the post is finished or has to wait."""
        while True:
            self._check_stop()
            try:
                remote = self._look(work)
                if self._act(work, remote):
                    return
            except SocialError as error:
                if self._handle(work, error):
                    return

    def _look(self, work: Work) -> Remote:
        if work.upload is None:
            state = work.platform.check(work.account, work.tokens)
            if state.used is not None and state.limit is not None and state.used >= state.limit:
                raise SocialError(
                    Trouble.LIMIT,
                    f"{TITLES[work.platform.name]} allows {state.limit} posts in 24 hours, and "
                    "they are used up. Try again later.",
                    code="limit",
                )
            upload = work.platform.begin(work.account, work.tokens, work.content)
            work.upload_began_at = utc_now()
            # Saved before the first byte. From here on, nobody starts a second upload.
            self._save(
                work.post_id,
                work.claim,
                upload_id=upload.id,
                upload_began_at=work.upload_began_at,
                upload_address=self._vault.lock_text(upload.address) if upload.address else "",
                total_bytes=work.content.video.size_bytes,
                sent_bytes=0,
            )
            work.upload, work.sent_bytes = upload, 0
            self._write_event(work.post_id, "The upload has begun.")
            return Remote(RemoteStage.UPLOADING, 0)
        return work.platform.look(work.tokens, work.upload, work.content.video)

    def _act(self, work: Work, remote: Remote) -> bool:
        """Do what the answer asks for. True: this worker has nothing left to do."""
        if remote.stage == RemoteStage.UPLOADING:
            if work.has_ended:
                return self._start_again(work)
            self._send(work, remote.received)
            return False
        if remote.stage == RemoteStage.PROCESSING:
            work.sent_bytes = max(work.sent_bytes, work.content.video.size_bytes)
            return self._wait(work)
        if remote.stage == RemoteStage.READY:
            return self._release(work)
        if remote.stage == RemoteStage.PUBLISHED:
            self._finish(work, remote.post_id)
            return True
        if remote.stage == RemoteStage.FAILED:
            if remote.may_repeat and work.failures < len(BREAKS):
                self._forget_upload(work)
                raise SocialError(Trouble.TEMPORARY, remote.message, code=remote.code)
            error = SocialError(Trouble.REFUSED, remote.message, code=remote.code)
            self._end(work.post_id, work.claim, remote.message, error)
            return True
        # GONE. Was it published before it disappeared?
        if work.may_exist and not remote.is_certain:
            found = self._search(work)
            if found.id:
                self._finish(work, found.id)
            else:
                error = SocialError(Trouble.REFUSED, "", code=remote.code)
                self._leave_unclear(work.post_id, work.claim, work.platform.name, error)
            return True
        self._forget_upload(work)
        raise SocialError(Trouble.TEMPORARY, "The upload was lost.", code=remote.code)

    def _send(self, work: Work, first: int) -> None:
        assert work.upload is not None  # noqa: S101
        last_beat = utc_now()

        def progress(sent: int) -> None:
            nonlocal last_beat
            self._check_stop()
            now = utc_now()
            if (now - last_beat).total_seconds() >= BEAT_SECONDS:
                last_beat = now
                self._save(work.post_id, work.claim, claimed_at=now, sent_bytes=sent)

        self._save(work.post_id, work.claim, claimed_at=utc_now(), sent_bytes=first)
        # The last byte can publish the post. So "everything is sent" is written down first.
        size = work.content.video.size_bytes
        if work.platform.publishes_by_itself:
            self._save(work.post_id, work.claim, sent_bytes=size)
            work.sent_bytes = size
        work.platform.send(work.tokens, work.upload, work.content.video, first, progress)
        self._save(work.post_id, work.claim, claimed_at=utc_now(), sent_bytes=size)
        work.sent_bytes = size
        if work.failures:
            work.failures = 0
            self._save(work.post_id, work.claim, failures=0)

    def _start_again(self, work: Work) -> bool:
        """Bytes are missing, and nobody takes them any more. Half a video never appears.

        This is the only safe moment for a new upload. An error while we send is none: the
        whole video can have arrived, and the platform has just not counted it yet. The
        reason for the error can also get lost, because Windows throws away an answer that
        comes while we are still sending.
        """
        if utc_now() - work.began_at >= LONGEST_WAIT:
            message = "The upload did not work for a whole day. Certainly nothing was posted."
            error = SocialError(Trouble.TEMPORARY, message, code="too_long")
            self._end(work.post_id, work.claim, message, error)
            return True
        self._forget_upload(work)
        work.failures = 0
        self._save(work.post_id, work.claim, failures=0)
        self._write_event(work.post_id, "The time for the upload was over. It begins again.")
        return False

    def _wait(self, work: Work) -> bool:
        """Let go of the post and look again later."""
        now = utc_now()
        if now - work.began_at > LONGEST_WAIT:
            error = SocialError(Trouble.TEMPORARY, "", code="too_long")
            self._leave_unclear(work.post_id, work.claim, work.platform.name, error)
            return True
        is_new = now - work.began_at < timedelta(minutes=2)
        pause = FIRST_LOOKS if is_new else LATER_LOOKS
        self._save(
            work.post_id,
            work.claim,
            claim=None,
            next_at=now + pause,
            sent_bytes=work.content.video.size_bytes,
        )
        return True

    def _release(self, work: Work) -> bool:
        """Say "publish". The answer can get lost, so the time is written down before."""
        assert work.upload is not None  # noqa: S101
        self._check_stop()
        is_first = work.released_at is None
        work.released_at = work.released_at or utc_now()
        # Fails if another worker has the post by now. Then nothing is published here.
        self._save(work.post_id, work.claim, claimed_at=utc_now(), released_at=work.released_at)
        try:
            post_id = work.platform.release(work.account, work.tokens, work.upload)
        except SocialError as error:
            if error.trouble != Trouble.TEMPORARY and is_first:
                # A clear no to the first request: the post does not exist.
                self._mark_account(work.account_id, error)
                self._end(work.post_id, work.claim, error.message, error)
                return True
            raise
        self._finish(work, post_id)
        return True

    # After a problem

    def _handle(self, work: Work, error: SocialError) -> bool:
        """Decide what helps. True: this worker lets go of the post."""
        if error.code == "access_token_invalid" and self._renew(work):
            return False
        if error.trouble == Trouble.TEMPORARY:
            if work.failures < len(BREAKS):
                self._pause(work.post_id, work.claim, work.failures, error)
                return True
            if work.may_exist and utc_now() - work.began_at < LONGEST_WAIT:
                # Never give up while the post could be there. Ask again, but rarely.
                self._pause(work.post_id, work.claim, len(BREAKS) - 1, error)
                return True
        self._mark_account(work.account_id, error)
        if work.may_exist:
            if (found := self._search(work)).id:
                self._finish(work, found.id)
                return True
            self._leave_unclear(work.post_id, work.claim, work.platform.name, error)
        else:
            self._end(work.post_id, work.claim, error.message, error)
        return True

    def _renew(self, work: Work) -> bool:
        """The key ended early. Get a new one, once."""
        if not work.tokens.refresh:
            return False
        with get_session_factory()() as session:
            account = accounts.get_account(session, work.account_id)
            try:
                fresh = accounts.open_tokens(session, self.settings, account, force=True)
            except SocialError:
                return False
        is_new = fresh.access != work.tokens.access
        # Without the second key, a wrong key cannot send us in circles.
        work.tokens = replace(fresh, refresh="")
        return is_new

    def _forget_upload(self, work: Work) -> None:
        work.upload, work.upload_began_at = None, None
        work.released_at, work.sent_bytes = None, 0
        self._save(
            work.post_id,
            work.claim,
            upload_id="",
            upload_began_at=None,
            upload_address="",
            sent_bytes=0,
            released_at=None,
        )

    def _pause(
        self, post_id: uuid.UUID, claim: uuid.UUID, failures: int, error: SocialError
    ) -> None:
        pause = BREAKS[min(failures, len(BREAKS) - 1)]
        logger.warning(
            "A post has to wait",
            extra={"post_id": str(post_id), "code": error.code, "failures": failures + 1},
        )
        self._save(
            post_id,
            claim,
            claim=None,
            next_at=utc_now() + pause,
            failures=failures + 1,
            problem=error.message,
            problem_code=error.code[:64],
            trouble=error.trouble.value,
        )
        self._write_event(post_id, error.message, error)

    def _pause_after_mistake(self, post_id: uuid.UUID, claim: uuid.UUID) -> None:
        error = SocialError(
            Trouble.TEMPORARY, "Something went wrong in ClipForge.", code="internal"
        )
        with session_scope() as session:
            failures, has_upload = session.execute(
                select(Post.failures, Post.upload_id != "").where(Post.id == post_id)
            ).one()
        try:
            if failures < len(BREAKS):
                self._pause(post_id, claim, failures, error)
            elif has_upload:
                name = self._platform_of(post_id)
                self._leave_unclear(post_id, claim, name, error)
            else:
                self._end(post_id, claim, error.message, error)
        except ClaimLostError:
            logger.warning("Another worker took this post", extra={"post_id": str(post_id)})

    @staticmethod
    def _platform_of(post_id: uuid.UUID) -> PlatformName:
        with session_scope() as session:
            return PlatformName(posts.get_post(session, post_id).platform)

    # The end

    def _search(self, work: Work) -> PublishedPost:
        try:
            return work.platform.find_post(
                work.account, work.tokens, "", work.content, work.released_at or work.began_at
            )
        except SocialError:
            return PublishedPost("")

    def _finish(self, work: Work, external_id: str) -> None:
        try:
            found = work.platform.find_post(
                work.account,
                work.tokens,
                external_id,
                work.content,
                work.released_at or work.began_at,
            )
        except SocialError:
            # The post is there. Only its link is missing.
            found = PublishedPost(external_id)
        now = utc_now()
        self._save(
            work.post_id,
            work.claim,
            **{
                **posts.FRESH,
                "status": PostStatus.PUBLISHED,
                "external_id": found.id[:64],
                "link": found.link,
                "published_at": now,
                "total_bytes": work.content.video.size_bytes,
                "sent_bytes": work.content.video.size_bytes,
            },
        )
        if not self.settings.social_test_server:
            with session_scope() as session:
                session.execute(
                    update(SocialAccount)
                    .where(SocialAccount.id == work.account_id, SocialAccount.verified_at.is_(None))
                    .values(verified_at=now)
                )
        self._write_event(work.post_id, "The post is published.")
        self._remove_copy(work.post_id)
        logger.info("Published a post", extra={"platform": work.platform.name.value})

    def _end(
        self,
        post_id: uuid.UUID,
        claim: uuid.UUID,
        message: str,
        error: SocialError | None = None,
    ) -> None:
        """The post does not exist, and only you can change that."""
        self._save(
            post_id,
            claim,
            **{
                **posts.FRESH,
                "status": PostStatus.FAILED,
                "problem": message,
                "problem_code": error.code[:64] if error else "",
                "trouble": (error.trouble if error else Trouble.REFUSED).value,
            },
        )
        self._write_event(post_id, message, error, is_problem=True)
        self._remove_copy(post_id)

    def _leave_unclear(
        self, post_id: uuid.UUID, claim: uuid.UUID, name: PlatformName, error: SocialError
    ) -> None:
        """Rather ask you than publish twice."""
        title = TITLES[name]
        message = f"{title} does not say if this post exists. Open {title} and look."
        self._save(
            post_id,
            claim,
            claim=None,
            next_at=None,
            status=PostStatus.UNCLEAR,
            problem=message,
            problem_code=error.code[:64],
            trouble=error.trouble.value,
        )
        self._write_event(post_id, message, error, is_problem=True)
        self._remove_copy(post_id)

    # Writing to the database

    def _save(self, post_id: uuid.UUID, held: uuid.UUID, **values: Any) -> None:
        """Write, but only while the post is ours."""
        with session_scope() as session:
            result = session.execute(
                update(Post)
                .where(Post.id == post_id, Post.claim == held)
                .values(**values, updated_at=utc_now())
            )
            assert isinstance(result, CursorResult)  # noqa: S101
            if result.rowcount != 1:
                raise ClaimLostError

    @staticmethod
    def _write_event(
        post_id: uuid.UUID, text: str, error: SocialError | None = None, *, is_problem: bool = False
    ) -> None:
        details = {"code": error.code, "log_id": error.log_id} if error else {}
        with session_scope() as session:
            post = posts.get_post(session, post_id)
            posts.add_event(
                session, post, text, is_problem=is_problem or error is not None, **details
            )

    @staticmethod
    def _mark_account(account_id: uuid.UUID | None, error: SocialError) -> None:
        if account_id is None or error.trouble != Trouble.RECONNECT:
            return
        with session_scope() as session:
            session.execute(
                update(SocialAccount)
                .where(SocialAccount.id == account_id)
                .values(problem=error.message)
            )

    def _remove_copy(self, post_id: uuid.UUID) -> None:
        # A virus scanner can hold the file for a moment. The next start removes it then.
        with suppress(OSError):
            self._storage.post_copy_path(post_id).unlink(missing_ok=True)

    def _check_stop(self) -> None:
        if self._should_stop():
            raise StoppedError
