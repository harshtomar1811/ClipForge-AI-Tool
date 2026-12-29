"""Accounts and posts. Nothing in here ever holds a token."""

import uuid
from datetime import datetime
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator

from clipforge.db.models import PostStatus
from clipforge.schemas.export import RenderRead
from clipforge.social.types import PlatformName, Trouble


class PlatformRead(BaseModel):
    """What a platform needs, and what it accepts."""

    name: PlatformName
    title: str
    can_connect: bool = Field(description="False: ClipForge prepares posts, and you upload them.")
    missing: list[str] = Field(description="Settings in .env that are still empty.")
    redirect: str = Field(description="The address to enter in your app at the platform.")
    is_limited: bool = Field(description="TikTok: posts can be seen only by you.")
    longest_title: int
    longest_text: int
    counts_bytes: bool = Field(description="Letters outside of English count more than once.")
    most_tags: int | None
    upload_page: str = Field(description="Where you upload a video yourself.")


class AccountRead(BaseModel):
    id: uuid.UUID
    platform: PlatformName
    name: str
    display_name: str
    problem: str = Field(description="Empty: the account works.")
    connected_at: datetime
    verified_at: datetime | None = Field(
        description="When the first real post from ClipForge appeared there."
    )
    planned_posts: int


class AccountStateRead(BaseModel):
    """What the platform allows right now."""

    used: int | None
    limit: int | None
    longest_ms: int | None
    privacy_options: list[str]
    comments_off: bool
    duets_off: bool
    stitches_off: bool


class ConnectAnswer(BaseModel):
    address: str = Field(description="The sign-in page of the platform. Open it in this tab.")


class GoodbyeRead(BaseModel):
    is_revoked: bool = Field(description="The platform confirmed that the keys are worthless now.")
    changed_posts: int = Field(description="Planned posts that are drafts again.")


class PostOptions(BaseModel):
    """What only some platforms know. Everything that shares more is off at first."""

    # Instagram
    share_to_feed: bool = True
    # Instagram and TikTok
    cover_ms: int = Field(default=0, ge=0)
    is_ai_generated: bool = False
    # TikTok
    privacy: str = Field(default="", max_length=40, description="Empty: you must choose first.")
    allow_comments: bool = False
    allow_duets: bool = False
    allow_stitches: bool = False
    promotes_own_brand: bool = False
    is_paid_partnership: bool = False


class PostSave(BaseModel):
    platform: PlatformName
    render_id: uuid.UUID
    account_id: uuid.UUID | None = Field(
        default=None, description="Empty: you upload this post yourself."
    )
    # The limits of the platforms are checked later, so a long text is not lost.
    title: str = Field(default="", max_length=200)
    text: str = Field(default="", max_length=10_000)
    options: PostOptions = PostOptions()


class ApproveRequest(BaseModel):
    content: str = Field(description="`content` of the post that you looked at.")
    local_time: datetime | None = Field(
        default=None, description="As on your clock, without a zone. Empty: now."
    )
    time_zone: str = Field(max_length=64, examples=["Asia/Kolkata"])
    rights_confirmed: bool = False


Link = Annotated[str, Field(max_length=500)]


class FinishRequest(BaseModel):
    """You uploaded the post yourself, or looked if it is there."""

    exists: bool = True
    link: Link = ""

    @field_validator("link")
    @classmethod
    def _only_web_addresses(cls, value: str) -> str:
        # The page shows it as a link, so an address like "javascript:" must not get in.
        value = value.strip()
        if value and (urlsplit(value).scheme != "https" or not urlsplit(value).hostname):
            raise ValueError("This is not a link. It must begin with https://")
        return value


class EventRead(BaseModel):
    at: datetime
    text: str
    is_problem: bool
    code: str
    log_id: str = Field(description="The number that the platform's support asks for.")


class PostRead(BaseModel):
    id: uuid.UUID
    platform: PlatformName
    account_id: uuid.UUID | None
    account_name: str
    by_hand: bool = Field(description="You upload this post yourself.")
    clip_title: str
    render: RenderRead | None = Field(description="Empty: the video was deleted.")
    picture: str
    title: str
    text: str
    options: PostOptions
    status: PostStatus
    due_at: datetime | None
    time_zone: str
    published_at: datetime | None
    link: str
    content: str = Field(description="Stands for what you see. Send it back to approve.")
    problems: list[str] = Field(description="As long as there is one, you cannot approve.")
    warnings: list[str]
    needs_rights: bool = Field(description="The video came from a link.")
    can_change: bool
    progress: float | None = Field(description="Of the upload, 0 to 1.")
    problem: str
    problem_code: str
    trouble: Trouble | None
    next_at: datetime | None = Field(description="When ClipForge looks again.")
    created_at: datetime


class PostDetail(PostRead):
    events: list[EventRead]
