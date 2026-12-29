"""What all platforms have in common."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Protocol


class PlatformName(StrEnum):
    YOUTUBE = "youtube"
    INSTAGRAM = "instagram"
    TIKTOK = "tiktok"


class Trouble(StrEnum):
    """What helps when a platform says no."""

    TEMPORARY = "temporary"  # Trying again later can work.
    RECONNECT = "reconnect"  # You have to sign in again.
    LIMIT = "limit"  # Too many posts for today.
    SETUP = "setup"  # Something is missing in the settings of your app or account.
    REFUSED = "refused"  # The same post will always be refused.


class SocialError(Exception):
    """A problem with a platform, in words for you. Never holds a token or an address."""

    def __init__(self, trouble: Trouble, message: str, *, code: str = "", log_id: str = "") -> None:
        super().__init__(message)
        self.trouble = trouble
        self.message = message
        self.code = code
        # The platform's own number for this answer. Its support asks for it.
        self.log_id = log_id


@dataclass(frozen=True, slots=True)
class Tokens:
    """The keys to one account. Whoever has them can post, so they are never shown."""

    access: str = field(repr=False)
    refresh: str = field(default="", repr=False)
    # Instagram: the key of the person, needed to give the permission back.
    person: str = field(default="", repr=False)
    expires_at: datetime | None = None
    refresh_expires_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class FoundAccount:
    """An account that you allowed ClipForge to use."""

    external_id: str
    # The name behind the @.
    name: str
    display_name: str
    tokens: Tokens


@dataclass(frozen=True, slots=True)
class AccountState:
    """What the platform allows for this account right now."""

    # Posts of the last 24 hours. None: the platform does not say.
    used: int | None = None
    limit: int | None = None
    longest_ms: int | None = None
    # TikTok: who may see a post, in the platform's own words.
    privacy_options: tuple[str, ...] = ()
    comments_off: bool = False
    duets_off: bool = False
    stitches_off: bool = False


@dataclass(frozen=True, slots=True)
class Video:
    """The finished clip that is sent."""

    path: Path
    size_bytes: int
    length_ms: int
    width: int
    height: int
    rate: float


@dataclass(frozen=True, slots=True)
class Content:
    """One post, exactly as you approved it."""

    video: Video
    text: str
    share_to_feed: bool = True
    cover_ms: int = 0
    is_ai_generated: bool = False
    privacy: str = ""
    allow_comments: bool = False
    allow_duets: bool = False
    allow_stitches: bool = False
    promotes_own_brand: bool = False
    is_paid_partnership: bool = False


@dataclass(frozen=True, slots=True)
class Upload:
    """A place at the platform where the video goes. Nobody can see anything yet."""

    id: str
    # Where the bytes go. For TikTok this address is a secret itself.
    address: str = field(default="", repr=False)


class RemoteStage(StrEnum):
    UPLOADING = "uploading"  # Bytes are missing.
    PROCESSING = "processing"  # The platform is busy with the video.
    READY = "ready"  # Complete, and it waits for the word "publish".
    PUBLISHED = "published"
    FAILED = "failed"
    GONE = "gone"  # This upload does not exist any more, and it was never published.


@dataclass(frozen=True, slots=True)
class Remote:
    """What the platform says about an upload."""

    stage: RemoteStage
    received: int = 0
    post_id: str = ""
    message: str = ""
    code: str = ""
    # After FAILED: nothing was published, and the same video can be sent once more.
    may_repeat: bool = False
    # After GONE: the platform says clearly that nothing was published.
    is_certain: bool = False


@dataclass(frozen=True, slots=True)
class PublishedPost:
    id: str
    link: str = ""


# Called with the number of bytes that are sent. Raises an error to stop.
Progress = Callable[[int], None]


class Platform(Protocol):
    """Everything ClipForge needs from a platform. A new platform is one new class."""

    name: PlatformName
    # True: the last byte publishes the video. False: only `release` does.
    publishes_by_itself: bool
    # How long the place for a video stays open. None: `look` tells when it is gone.
    upload_lasts: timedelta | None

    def login_address(self, state: str, verifier: str) -> str:
        """The page of the platform where you sign in. ClipForge never sees your password."""

    def finish_login(self, code: str, verifier: str) -> list[FoundAccount]:
        """Swap the short code for the keys of your accounts."""

    def refresh(self, tokens: Tokens) -> Tokens:
        """New keys, without asking you."""

    def revoke(self, tokens: Tokens) -> None:
        """Give the permission back."""

    def check(self, account: str, tokens: Tokens) -> AccountState:
        """Ask what is allowed right now."""

    def begin(self, account: str, tokens: Tokens, content: Content) -> Upload:
        """Reserve a place for the video. Nothing is visible yet."""

    def send(
        self, tokens: Tokens, upload: Upload, video: Video, first: int, progress: Progress
    ) -> None:
        """Send the bytes from `first` on."""

    def look(self, tokens: Tokens, upload: Upload, video: Video) -> Remote:
        """Ask how far this upload is. Always the first step after a problem."""

    def release(self, account: str, tokens: Tokens, upload: Upload) -> str:
        """Publish a READY upload. Returns the ID of the post."""

    def find_post(
        self, account: str, tokens: Tokens, post_id: str, content: Content, since: datetime
    ) -> PublishedPost:
        """The link of a published post, if the platform tells it."""
