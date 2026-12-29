"""Turns accounts and posts into the shapes of the API."""

from sqlalchemy.orm import Session

from clipforge.core.config import Settings
from clipforge.db.models import Post, PostStatus, SocialAccount
from clipforge.schemas.social import (
    AccountRead,
    AccountStateRead,
    EventRead,
    PlatformRead,
    PostDetail,
    PostOptions,
    PostRead,
)
from clipforge.services import accounts, posts
from clipforge.services.clip_pictures import picture_address
from clipforge.services.export_views import read_render
from clipforge.social.registry import read_setup
from clipforge.social.rules import RULES, TITLES
from clipforge.social.types import AccountState, PlatformName, Trouble

UPLOAD_PAGES = {
    PlatformName.YOUTUBE: "https://www.youtube.com/upload",
    PlatformName.INSTAGRAM: "https://www.instagram.com/",
    PlatformName.TIKTOK: "https://www.tiktok.com/upload",
}


def read_platforms(settings: Settings) -> list[PlatformRead]:
    answers = []
    for name in PlatformName:
        setup, rules = read_setup(settings, name), RULES[name]
        answers.append(
            PlatformRead(
                name=name,
                title=TITLES[name],
                can_connect=setup.can_connect,
                missing=list(setup.missing),
                redirect=setup.redirect,
                is_limited=name == PlatformName.TIKTOK and not settings.tiktok_audited,
                longest_title=rules.longest_title,
                longest_text=rules.longest_text,
                counts_bytes=name == PlatformName.YOUTUBE,
                most_tags=rules.most_tags,
                upload_page=UPLOAD_PAGES[name],
            )
        )
    return answers


def read_account(session: Session, account: SocialAccount) -> AccountRead:
    return AccountRead(
        id=account.id,
        platform=PlatformName(account.platform),
        name=account.name,
        display_name=account.display_name,
        problem=account.problem,
        connected_at=account.connected_at,
        verified_at=account.verified_at,
        planned_posts=accounts.count_planned(session, account.id),
    )


def read_state(state: AccountState) -> AccountStateRead:
    return AccountStateRead(
        used=state.used,
        limit=state.limit,
        longest_ms=state.longest_ms,
        privacy_options=list(state.privacy_options),
        comments_off=state.comments_off,
        duets_off=state.duets_off,
        stitches_off=state.stitches_off,
    )


def read_post(session: Session, settings: Settings, post: Post) -> PostRead:
    is_open = post.status in posts.CHANGEABLE
    progress = None
    if post.status == PostStatus.PUBLISHING and post.total_bytes:
        progress = min(1.0, post.sent_bytes / post.total_bytes)
    return PostRead(
        id=post.id,
        platform=PlatformName(post.platform),
        account_id=post.account_id,
        account_name=post.account_name,
        by_hand=post.account_id is None and not post.account_name,
        clip_title=post.clip_title,
        render=read_render(post.render) if post.render else None,
        picture=picture_address(post.render.clip) if post.render else "",
        title=post.title,
        text=post.text,
        options=PostOptions.model_validate(post.options),
        status=PostStatus(post.status),
        due_at=post.due_at,
        time_zone=post.time_zone,
        published_at=post.published_at,
        link=post.link,
        content=posts.fingerprint(post),
        problems=posts.find_problems(settings, post) if is_open else [],
        warnings=posts.find_warnings(session, post) if is_open else [],
        needs_rights=posts.needs_rights(post),
        can_change=is_open,
        progress=progress,
        problem=post.problem,
        problem_code=post.problem_code,
        trouble=Trouble(post.trouble) if post.trouble else None,
        next_at=post.next_at,
        created_at=post.created_at,
    )


def read_detail(session: Session, settings: Settings, post: Post) -> PostDetail:
    return PostDetail(
        **dict(read_post(session, settings, post)),
        events=[
            EventRead(
                at=event.at,
                text=event.text,
                is_problem=event.is_problem,
                code=event.details.get("code", ""),
                log_id=event.details.get("log_id", ""),
            )
            for event in post.events
        ],
    )


def write_text_file(post: Post) -> str:
    """Title and text of a post, ready to copy."""
    parts = [post.title, post.text] if post.title else [post.text]
    return "\n\n".join(part for part in parts if part) + "\n"
