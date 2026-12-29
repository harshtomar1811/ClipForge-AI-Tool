"""Rules for posts. Nothing is sent without your approval of exactly this content."""

import hashlib
import json
import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, CursorResult, select, update
from sqlalchemy.orm import Session, selectinload

from clipforge.core.config import Settings
from clipforge.core.errors import AppError, ConflictError, NotFoundError
from clipforge.db.models import (
    Clip,
    Post,
    PostEvent,
    PostStatus,
    Render,
    SocialAccount,
    SourceType,
)
from clipforge.db.types import utc_now
from clipforge.schemas.social import PostOptions, PostSave
from clipforge.social.rules import TITLES, find_text_problems, find_video_problems
from clipforge.social.tiktok import ONLY_ME
from clipforge.social.types import PlatformName, Video
from clipforge.storage.files import Storage

logger = logging.getLogger(__name__)

# You can change a post only while ClipForge has nothing to do with it.
CHANGEABLE = (PostStatus.DRAFT, PostStatus.FAILED, PostStatus.MISSED)
LATEST = timedelta(days=366)

# What a post looks like before anything was sent.
FRESH: dict[str, Any] = {
    "claim": None,
    "claimed_at": None,
    "next_at": None,
    "began_at": None,
    "upload_id": "",
    "upload_began_at": None,
    "upload_address": "",
    "sent_bytes": 0,
    "total_bytes": 0,
    "released_at": None,
    "failures": 0,
    "problem": "",
    "problem_code": "",
    "trouble": "",
}
_NOT_APPROVED: dict[str, Any] = {
    "status": PostStatus.DRAFT,
    "approved_at": None,
    "approved_content": "",
    "due_at": None,
}


def get_post(session: Session, post_id: uuid.UUID) -> Post:
    post = session.get(Post, post_id, populate_existing=True)
    if post is None:
        raise NotFoundError("This post does not exist any more.")
    return post


def list_posts(session: Session) -> Sequence[Post]:
    return session.scalars(
        select(Post)
        .options(
            selectinload(Post.account),
            selectinload(Post.render).selectinload(Render.clip).selectinload(Clip.project),
        )
        .order_by(Post.due_at.is_(None), Post.due_at, Post.created_at)
    ).all()


# Writing


def create_post(session: Session, wish: PostSave) -> Post:
    render = _get_render(session, wish.render_id)
    post = Post(
        id=uuid.uuid4(), platform=wish.platform, clip_title=render.clip.title, render_id=render.id
    )
    _write(session, post, wish)
    session.add(post)
    session.commit()
    return post


def change_post(session: Session, post_id: uuid.UUID, wish: PostSave) -> Post:
    """Save what you changed. An earlier approval does not count for the new content."""
    post = get_post(session, post_id)
    if post.status not in CHANGEABLE:
        raise ConflictError("Take the post back before you change it.")
    if wish.platform != post.platform:
        raise AppError("The platform of a post cannot be changed. Make a new post.")
    render = _get_render(session, wish.render_id)
    post.render_id, post.clip_title = render.id, render.clip.title
    _write(session, post, wish)
    for name, value in {**FRESH, **_NOT_APPROVED}.items():
        setattr(post, name, value)
    session.commit()
    return post


def _write(session: Session, post: Post, wish: PostSave) -> None:
    account = session.get(SocialAccount, wish.account_id) if wish.account_id else None
    if wish.account_id and (account is None or account.platform != wish.platform):
        raise AppError("This account is not connected any more. Choose another one.")
    post.account_id = account.id if account else None
    post.account_name = account.name if account else ""
    post.title, post.text = wish.title.strip(), wish.text.strip()
    post.options = wish.options.model_dump(mode="json")


def _get_render(session: Session, render_id: uuid.UUID) -> Render:
    render = session.get(Render, render_id)
    if render is None or render.path is None:
        raise AppError("Export the clip first. Only a finished video can be posted.")
    return render


def delete_post(session: Session, post_id: uuid.UUID) -> None:
    post = get_post(session, post_id)
    if post.status == PostStatus.PUBLISHING:
        raise ConflictError("This post is on its way. Wait until it is finished.")
    session.delete(post)
    session.commit()


# Problems and warnings


def fingerprint(post: Post) -> str:
    """Stands for everything that will be public. Any change gives another one."""
    size = post.render.size_bytes if post.render else None
    parts = [
        post.platform,
        str(post.account_id),
        str(post.render_id),
        size,
        post.title,
        post.text,
        post.options,
    ]
    text = json.dumps(parts, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def read_video(settings: Settings, render: Render) -> Video:
    assert render.path is not None  # noqa: S101 - only finished exports get here
    return Video(
        path=Storage(settings.data_dir).absolute(render.path),
        size_bytes=render.size_bytes or 0,
        length_ms=render.duration_ms or 0,
        width=render.width,
        height=render.height,
        rate=float(render.frame_rate),
    )


def find_problems(settings: Settings, post: Post) -> list[str]:
    """Everything that a platform would refuse. An empty list means: it can be approved."""
    platform = PlatformName(post.platform)
    problems = find_text_problems(platform, post.title, post.text)
    if post.render is None or post.render.path is None:
        problems.append("The video was deleted. Export the clip again and choose it here.")
    else:
        video = read_video(settings, post.render)
        if not video.path.is_file():
            problems.append("The video file is missing. Export the clip again.")
        problems += find_video_problems(platform, video)
    if post.account is None:
        if post.account_name:
            problems.append("This account is not connected any more. Choose another one.")
        return problems
    if post.account.problem:
        problems.append(f"{TITLES[platform]}: {post.account.problem}")
    options = PostOptions.model_validate(post.options)
    if platform == PlatformName.TIKTOK:
        if not options.privacy:
            problems.append("Choose who can see the post.")
        if options.is_paid_partnership and options.privacy == ONLY_ME:
            problems.append("TikTok does not allow paid partnerships that only you can see.")
    return problems


def find_warnings(session: Session, post: Post) -> list[str]:
    """Things you should know, although the post is possible."""
    if post.render_id is None:
        return []
    twins = session.scalars(
        select(Post).where(
            Post.id != post.id,
            Post.render_id == post.render_id,
            Post.platform == post.platform,
            Post.status.in_((PostStatus.PUBLISHED, PostStatus.PLANNED, PostStatus.PUBLISHING)),
        )
    ).all()
    if any(twin.status == PostStatus.PUBLISHED for twin in twins):
        return ["You already posted this video there."]
    if twins:
        return ["Another post with the same video is already planned there."]
    return []


def needs_rights(post: Post) -> bool:
    """A video from a link may belong to somebody else. So you confirm each post."""
    return post.render is not None and post.render.clip.project.source_type == SourceType.YOUTUBE


# Approving


@dataclass(frozen=True, slots=True)
class Moment:
    """When to post. Without a time: now."""

    local_time: datetime | None
    time_zone: str


def read_moment(moment: Moment) -> datetime:
    """Turn "8 in the evening in India" into UTC."""
    now = utc_now()
    try:
        zone = ZoneInfo(moment.time_zone)
    except (ValueError, OSError, KeyError) as error:
        raise AppError(f"This time zone is not known: {moment.time_zone[:64]}") from error
    if moment.local_time is None:
        return now
    if moment.local_time.tzinfo is not None:
        raise AppError("Send the time as it stands on the clock, without a zone.")
    due = moment.local_time.replace(tzinfo=zone).astimezone(UTC)
    if due.astimezone(zone).replace(tzinfo=None) != moment.local_time:
        # In spring, many countries jump from 2 to 3 o'clock.
        raise AppError("The clock is changed at this moment, so this time does not exist.")
    if due <= now:
        raise AppError("This time is already over.")
    if due > now + LATEST:
        raise AppError("You can plan at most one year ahead.")
    return due


def approve_post(
    session: Session,
    settings: Settings,
    post_id: uuid.UUID,
    *,
    content: str,
    moment: Moment,
    rights_confirmed: bool,
) -> Post:
    """You looked at the post and said yes. From now on, ClipForge may send it.

    `content` is the fingerprint of what stood on your screen. If another tab changed the
    post meanwhile, you approved something else, and nothing happens.
    """
    post = get_post(session, post_id)
    if post.status not in CHANGEABLE:
        raise ConflictError("This post is already approved.")
    if content != fingerprint(post):
        raise ConflictError("The post was changed in another tab. Look at it again.")
    if problems := find_problems(settings, post):
        raise AppError(problems[0], details={"problems": problems})
    if needs_rights(post) and not rights_confirmed:
        raise AppError("Confirm that you own this video or are allowed to post it.")
    due, now = read_moment(moment), utc_now()
    is_moved = move(
        session,
        post,
        CHANGEABLE,
        **{
            **FRESH,
            "status": PostStatus.PLANNED,
            "due_at": due,
            "time_zone": moment.time_zone,
            "approved_at": now,
            "approved_content": content,
            "rights_confirmed_at": now if rights_confirmed else None,
        },
    )
    if not is_moved:
        raise ConflictError("This post is already approved.")
    add_event(session, post, "You approved this post.")
    session.commit()
    return get_post(session, post_id)


def take_back(session: Session, post_id: uuid.UUID) -> Post:
    """Stop a planned post. Works until the moment it begins."""
    post = get_post(session, post_id)
    allowed = (PostStatus.PLANNED, PostStatus.MISSED, PostStatus.YOUR_TURN)
    if not move(session, post, allowed, **{**FRESH, **_NOT_APPROVED}):
        raise ConflictError("This post has already begun, so it cannot be stopped any more.")
    add_event(session, post, "You took this post back.")
    session.commit()
    return get_post(session, post_id)


def finish_by_hand(session: Session, post_id: uuid.UUID, *, exists: bool, link: str) -> Post:
    """You uploaded the post yourself, or you looked if it exists."""
    post = get_post(session, post_id)
    if exists:
        values = {
            **FRESH,
            "status": PostStatus.PUBLISHED,
            "link": link,
            "published_at": utc_now(),
        }
        allowed = [PostStatus.YOUR_TURN, PostStatus.UNCLEAR]
        if post.account_id is None:
            # Nobody has to wait for the planned time.
            allowed.append(PostStatus.PLANNED)
        text = "You uploaded this post." if post.account_id is None else "You found this post."
    else:
        values, allowed = {**FRESH, **_NOT_APPROVED}, [PostStatus.UNCLEAR]
        text = "You looked: this post does not exist."
    if not move(session, post, allowed, **values):
        raise ConflictError("The post has changed in the meantime.")
    add_event(session, post, text)
    session.commit()
    return get_post(session, post_id)


def move(session: Session, post: Post, allowed: Sequence[PostStatus], **values: Any) -> bool:
    """Change a post in one step, and only if it is still in an allowed state."""
    condition: ColumnElement[bool] = (Post.id == post.id) & Post.status.in_(allowed)
    result = session.execute(update(Post).where(condition).values(**values, updated_at=utc_now()))
    assert isinstance(result, CursorResult)  # noqa: S101
    return result.rowcount == 1


def add_event(
    session: Session, post: Post, text: str, *, is_problem: bool = False, **details: Any
) -> None:
    event = PostEvent(
        id=uuid.uuid4(), post_id=post.id, text=text, is_problem=is_problem, details=details
    )
    session.add(event)


# Protecting videos


def refuse_if_waiting(session: Session, *conditions: ColumnElement[bool]) -> None:
    """A video that is planned somewhere cannot be deleted by accident."""
    post = session.scalar(
        select(Post)
        .join(Render, Render.id == Post.render_id)
        .join(Clip, Clip.id == Render.clip_id)
        .where(*conditions, Post.status.in_((PostStatus.PLANNED, PostStatus.PUBLISHING)))
        .limit(1)
    )
    if post is not None:
        name = TITLES[PlatformName(post.platform)]
        raise ConflictError(
            f'"{post.clip_title}" is planned for {name}. Take the post back first, on the page '
            "Scheduled posts."
        )
