"""Publishing: your accounts, your posts, and what happened to them."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from clipforge.db.base import Base, one_of
from clipforge.db.types import UtcDateTime, utc_now
from clipforge.social.types import PlatformName

if TYPE_CHECKING:
    from clipforge.db.models.editing import Render


class SocialAccount(Base):
    """An account that you allowed ClipForge to use."""

    __tablename__ = "social_accounts"
    __table_args__ = (
        one_of("platform", PlatformName),
        # Connecting the same account again replaces its keys.
        UniqueConstraint("platform", "external_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    platform: Mapped[str] = mapped_column(String(16))
    external_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(100))
    display_name: Mapped[str] = mapped_column(String(100))
    # Encrypted. The key is in the Credential Manager of Windows, see social/vault.py.
    tokens: Mapped[str] = mapped_column(Text)
    # Counts every new set of keys, so two processes never save an old one over a new one.
    tokens_number: Mapped[int] = mapped_column(Integer, default=1)
    expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    # Empty: the account works. Otherwise: why you have to connect it again.
    problem: Mapped[str] = mapped_column(Text, default="")
    connected_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    # When a real post from ClipForge appeared there for the first time.
    verified_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)


class SocialLogin(Base):
    """A sign-in that has begun. It can be finished once, and only within ten minutes."""

    __tablename__ = "social_logins"
    __table_args__ = (one_of("platform", PlatformName),)

    # Only a fingerprint of the one-time code that the platform must bring back.
    state_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    platform: Mapped[str] = mapped_column(String(16))
    # Encrypted. Proves that the sign-in is finished by the program that began it (PKCE).
    verifier: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)


class PostStatus(StrEnum):
    DRAFT = "draft"  # Not approved. ClipForge does nothing with it.
    PLANNED = "planned"  # Approved, and waiting for its time.
    PUBLISHING = "publishing"
    PUBLISHED = "published"
    YOUR_TURN = "your_turn"  # Its time has come, and you upload it.
    MISSED = "missed"  # The computer was off. You decide what happens.
    UNCLEAR = "unclear"  # The platform does not say if the post exists. You have to look.
    FAILED = "failed"


class Post(Base):
    """One clip for one platform."""

    __tablename__ = "posts"
    __table_args__ = (
        one_of("platform", PlatformName),
        one_of("status", PostStatus),
        Index("ix_posts_status_due_at", "status", "due_at"),
        Index("ix_posts_render_id", "render_id"),
        Index("ix_posts_account_id", "account_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    platform: Mapped[str] = mapped_column(String(16))
    # Empty: you upload this post yourself.
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("social_accounts.id", ondelete="SET NULL"), default=None
    )
    # The list of old posts stays complete when an account or a video is removed.
    account_name: Mapped[str] = mapped_column(String(100), default="")
    render_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("renders.id", ondelete="SET NULL"), default=None
    )
    clip_title: Mapped[str] = mapped_column(String(200))

    title: Mapped[str] = mapped_column(String(200), default="")
    text: Mapped[str] = mapped_column(Text, default="")
    # What only one platform knows, for example who may see the post.
    options: Mapped[dict[str, Any]] = mapped_column(default=dict)

    status: Mapped[str] = mapped_column(String(16), default=PostStatus.DRAFT)
    # Always UTC. The zone is kept to show the time as you meant it.
    due_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    time_zone: Mapped[str] = mapped_column(String(64), default="UTC")
    approved_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    # A fingerprint of everything you approved. One changed letter makes it wrong.
    approved_content: Mapped[str] = mapped_column(String(64), default="")
    # For videos from a link: when you confirmed that you may post them.
    rights_confirmed_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)

    # The work. Whoever holds the claim publishes, and nobody else.
    claim: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    claimed_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    # When to go on, for example after a break.
    next_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    began_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    # The upload at the platform, saved before the first byte is sent.
    upload_id: Mapped[str] = mapped_column(String(128), default="")
    # Some platforms close this place again after a while.
    upload_began_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    # Encrypted, because for TikTok this address alone is enough to upload.
    upload_address: Mapped[str] = mapped_column(Text, default="")
    sent_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    total_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    # When ClipForge first asked the platform to publish. After that, never start again blindly.
    released_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    failures: Mapped[int] = mapped_column(Integer, default=0)

    problem: Mapped[str] = mapped_column(Text, default="")
    problem_code: Mapped[str] = mapped_column(String(64), default="")
    # What would help: connect again, wait, or change the post.
    trouble: Mapped[str] = mapped_column(String(16), default="")
    external_id: Mapped[str] = mapped_column(String(64), default="")
    link: Mapped[str] = mapped_column(Text, default="")
    published_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now, onupdate=utc_now)

    account: Mapped[SocialAccount | None] = relationship()
    render: Mapped["Render | None"] = relationship()
    events: Mapped[list["PostEvent"]] = relationship(
        back_populates="post",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="PostEvent.at",
    )


class PostEvent(Base):
    """One line in the history of a post. It is only added to, never changed."""

    __tablename__ = "post_events"
    __table_args__ = (Index("ix_post_events_post_id", "post_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"))
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    text: Mapped[str] = mapped_column(Text)
    is_problem: Mapped[bool] = mapped_column(Boolean, default=False)
    # The platform's code and its number for support.
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    post: Mapped[Post] = relationship(back_populates="events")
