"""TikTok: posts videos through the official Content Posting API.

Until TikTok has checked an app (audit), its posts can be seen only by you, and your
account must be private while it posts. TikTok checks only apps for a wide audience.

The video is sent in pieces. With the last piece, TikTok publishes it by itself. There is
no second step, so an upload must never begin again while the old one could still end well.
"""

import hashlib
import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode, urlsplit

from clipforge.social.http import Answer, FilePart, Http
from clipforge.social.types import (
    AccountState,
    Content,
    FoundAccount,
    PlatformName,
    Progress,
    PublishedPost,
    Remote,
    RemoteStage,
    SocialError,
    Tokens,
    Trouble,
    Upload,
    Video,
)

logger = logging.getLogger(__name__)

SCOPES = ("user.info.basic", "video.publish")
ONLY_ME = "SELF_ONLY"
# TikTok allows 5 to 64 MB for each piece. Small ones lose less when a connection breaks.
PIECE_BYTES = 10_000_000


class TikTok:
    name = PlatformName.TIKTOK
    publishes_by_itself = True
    # "The upload_url is valid for one hour after issuance."
    upload_lasts: timedelta | None = timedelta(hours=1)

    def __init__(
        self,
        client_key: str,
        client_secret: str,
        redirect: str,
        *,
        is_audited: bool = False,
        api: str = "https://open.tiktokapis.com",
        login: str = "https://www.tiktok.com",
    ) -> None:
        self._key, self._secret, self._redirect = client_key, client_secret, redirect
        self._is_audited = is_audited
        self._api, self._login = f"{api}/v2", f"{login}/v2/auth/authorize/"
        self._http = Http("TikTok")

    # Signing in

    def login_address(self, state: str, verifier: str) -> str:
        # TikTok wants this value in hexadecimal, unlike all other platforms.
        challenge = hashlib.sha256(verifier.encode()).hexdigest()
        query = {
            "client_key": self._key,
            "scope": ",".join(SCOPES),
            "response_type": "code",
            "redirect_uri": self._redirect,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        return f"{self._login}?{urlencode(query)}"

    def finish_login(self, code: str, verifier: str) -> list[FoundAccount]:
        answer = self._token(
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self._redirect,
                "code_verifier": verifier,
            }
        )
        if "video.publish" not in str(answer.get("scope", "")).split(","):
            raise SocialError(
                Trouble.SETUP,
                "TikTok did not give the permission to post videos. Connect again and allow it. "
                "Your TikTok app also needs the product Content Posting API with Direct Post.",
                code="permission_missing",
            )
        tokens = self._read_tokens(answer)
        creator = self._ask("post/publish/creator_info/query/", tokens.access)
        name = str(creator.get("creator_username", ""))
        return [
            FoundAccount(
                external_id=str(answer["open_id"]),
                name=name,
                display_name=str(creator.get("creator_nickname") or name),
                tokens=tokens,
            )
        ]

    def refresh(self, tokens: Tokens) -> Tokens:
        answer = self._token({"grant_type": "refresh_token", "refresh_token": tokens.refresh})
        return self._read_tokens(answer)

    def revoke(self, tokens: Tokens) -> None:
        form = {"client_key": self._key, "client_secret": self._secret, "token": tokens.access}
        answer = self._http.ask("POST", f"{self._api}/oauth/revoke/", form=form)
        if answer.status >= 400 or answer.body.get("error"):
            raise SocialError(Trouble.TEMPORARY, "TikTok did not confirm this.", code="revoke")

    def _token(self, values: dict[str, str]) -> dict[str, Any]:
        form = {"client_key": self._key, "client_secret": self._secret, **values}
        answer = self._http.ask("POST", f"{self._api}/oauth/token/", form=form)
        error = str(answer.body.get("error") or "")
        if answer.status < 400 and not error and answer.body.get("access_token"):
            return answer.body
        log_id = str(answer.body.get("log_id", ""))
        logger.warning("TikTok refused the sign-in", extra={"reason": error, "log_id": log_id})
        if answer.status >= 500 or answer.status == 429:
            raise SocialError(Trouble.TEMPORARY, "TikTok is busy right now.", code=error)
        if error in ("invalid_client", "invalid_request", "unauthorized_client"):
            raise SocialError(
                Trouble.SETUP,
                "TikTok did not accept your app. Compare the client key, the client secret and "
                f"the address for redirects: {self._redirect}",
                code=error,
                log_id=log_id,
            )
        raise SocialError(
            Trouble.RECONNECT, "TikTok wants you to sign in again.", code=error, log_id=log_id
        )

    @staticmethod
    def _read_tokens(answer: dict[str, Any]) -> Tokens:
        now = _now()
        return Tokens(
            access=str(answer["access_token"]),
            # TikTok can send a new one each time. The old one then stops working.
            refresh=str(answer.get("refresh_token", "")),
            expires_at=now + timedelta(seconds=int(answer.get("expires_in") or 86_400)),
            refresh_expires_at=now
            + timedelta(seconds=int(answer.get("refresh_expires_in") or 31_536_000)),
        )

    # Publishing

    def check(self, account: str, tokens: Tokens) -> AccountState:
        creator = self._ask("post/publish/creator_info/query/", tokens.access)
        options = tuple(str(option) for option in creator.get("privacy_level_options") or ())
        if not self._is_audited:
            options = tuple(option for option in options if option == ONLY_ME)
        seconds = creator.get("max_video_post_duration_sec")
        return AccountState(
            longest_ms=int(seconds) * 1_000 if seconds else None,
            privacy_options=options,
            comments_off=bool(creator.get("comment_disabled")),
            duets_off=bool(creator.get("duet_disabled")),
            stitches_off=bool(creator.get("stitch_disabled")),
        )

    def begin(self, account: str, tokens: Tokens, content: Content) -> Upload:
        # TikTok asks every app to do this right before each post.
        state = self.check(account, tokens)
        video = content.video
        if content.privacy not in state.privacy_options:
            raise SocialError(
                Trouble.REFUSED,
                "TikTok does not allow this choice of who can see the post any more. Choose again.",
                code="privacy_level_option_mismatch",
            )
        if state.longest_ms is not None and video.length_ms > state.longest_ms:
            seconds = state.longest_ms // 1_000
            raise SocialError(
                Trouble.REFUSED,
                f"Your TikTok account can post videos of at most {seconds} seconds.",
                code="duration_check_failed",
            )
        piece, count = plan_pieces(video.size_bytes)
        data = self._ask(
            "post/publish/video/init/",
            tokens.access,
            {
                "post_info": {
                    "title": content.text,
                    "privacy_level": content.privacy,
                    "disable_comment": state.comments_off or not content.allow_comments,
                    "disable_duet": state.duets_off or not content.allow_duets,
                    "disable_stitch": state.stitches_off or not content.allow_stitches,
                    "video_cover_timestamp_ms": content.cover_ms,
                    "brand_content_toggle": content.is_paid_partnership,
                    "brand_organic_toggle": content.promotes_own_brand,
                    "is_aigc": content.is_ai_generated,
                },
                "source_info": {
                    "source": "FILE_UPLOAD",
                    "video_size": video.size_bytes,
                    "chunk_size": piece,
                    "total_chunk_count": count,
                },
            },
        )
        upload = Upload(id=str(data.get("publish_id", "")), address=str(data.get("upload_url", "")))
        if not upload.id or not self._is_trusted(upload.address):
            raise SocialError(Trouble.TEMPORARY, "TikTok did not take the video.", code="no_id")
        return upload

    def _is_trusted(self, address: str) -> bool:
        """Your video goes only to TikTok, whatever an answer says."""
        found, own = urlsplit(address), urlsplit(self._api)
        if found.netloc == own.netloc and found.scheme == own.scheme:
            return True
        return found.scheme == "https" and (found.hostname or "").endswith(".tiktokapis.com")

    def send(
        self, tokens: Tokens, upload: Upload, video: Video, first: int, progress: Progress
    ) -> None:
        size = video.size_bytes
        piece, count = plan_pieces(size)
        while first < size:
            number = min(first // piece, count - 1)
            end = size if number == count - 1 else (number + 1) * piece
            headers = {
                "Content-Type": "video/mp4",
                "Content-Range": f"bytes {first}-{end - 1}/{size}",
            }
            with FilePart(video.path, first, end - first, progress) as part:
                answer = self._http.send_file("PUT", upload.address, headers, part)
            if answer.status not in (200, 201, 206):
                # The next look tells how far the upload really is.
                code = {403: "upload_expired", 404: "upload_expired"}.get(answer.status, "upload")
                raise SocialError(Trouble.TEMPORARY, "TikTok stopped the upload.", code=code)
            first = end

    def look(self, tokens: Tokens, upload: Upload, video: Video) -> Remote:
        try:
            data = self._ask("post/publish/status/fetch/", tokens.access, {"publish_id": upload.id})
        except SocialError as error:
            if error.code == "invalid_publish_id":
                return Remote(RemoteStage.GONE, code=error.code)
            raise
        state, received = str(data.get("status", "")), int(data.get("uploaded_bytes") or 0)
        if state == "PUBLISH_COMPLETE":
            ids = data.get("publicaly_available_post_id") or data.get("publicly_available_post_id")
            return Remote(RemoteStage.PUBLISHED, received, post_id=str(ids[0]) if ids else "")
        if state == "FAILED":
            reason = str(data.get("fail_reason", ""))
            message = _FAILED.get(reason, "TikTok could not publish the video.")
            return Remote(
                RemoteStage.FAILED, message=message, code=reason, may_repeat=reason == "internal"
            )
        if state == "PROCESSING_UPLOAD" and received < video.size_bytes:
            return Remote(RemoteStage.UPLOADING, received)
        return Remote(RemoteStage.PROCESSING, received)

    def release(self, account: str, tokens: Tokens, upload: Upload) -> str:
        """TikTok publishes by itself after the last piece."""
        return ""

    def find_post(
        self, account: str, tokens: Tokens, post_id: str, content: Content, since: datetime
    ) -> PublishedPost:
        if not post_id:
            # Private posts have no public number.
            return PublishedPost("")
        name = self._ask("post/publish/creator_info/query/", tokens.access).get("creator_username")
        return PublishedPost(post_id, f"https://www.tiktok.com/@{name}/video/{post_id}")

    # Talking to TikTok

    def _ask(self, path: str, token: str, values: dict[str, Any] | None = None) -> dict[str, Any]:
        answer = self._http.ask("POST", f"{self._api}/{path}", bearer=token, json=values or {})
        # Some errors arrive with the status 200, so the text decides.
        error = answer.body.get("error") or {}
        code = str(error.get("code", "")) if isinstance(error, dict) else ""
        if answer.status < 400 and code == "ok":
            data = answer.body.get("data")
            return data if isinstance(data, dict) else {}
        log_id = str(error.get("log_id", "")) if isinstance(error, dict) else ""
        logger.warning(
            "TikTok refused a request",
            extra={"status": answer.status, "code": code, "log_id": log_id},
        )
        raise _explain(answer, code, log_id)


def _now() -> datetime:
    return datetime.now(UTC)


def plan_pieces(size: int) -> tuple[int, int]:
    """The size of a piece and their number. The last piece also takes the rest."""
    count = size // PIECE_BYTES
    return (PIECE_BYTES, count) if count > 1 else (size, 1)


_FAILED = {
    "auth_removed": "You removed the permission in TikTok while the video was on its way.",
    "duration_check_failed": "TikTok does not accept the length of this video.",
    "file_format_check_failed": "TikTok does not accept the format of this video.",
    "frame_rate_check_failed": "TikTok does not accept the number of pictures a second.",
    "internal": "TikTok had a problem of its own.",
    "spam_risk": "TikTok blocked this post, because it looks like spam to them.",
    "spam_risk_text": "TikTok blocked the text of this post.",
    "spam_risk_too_many_posts": "Too many posts for today. Use the TikTok app, or wait a day.",
    "spam_risk_user_banned_from_posting": "TikTok does not allow this account to post.",
}


def _explain(answer: Answer, code: str, log_id: str) -> SocialError:
    known = {
        "access_token_invalid": (Trouble.RECONNECT, "TikTok wants you to sign in again."),
        "scope_not_authorized": (
            Trouble.RECONNECT,
            "TikTok did not give the permission to post. Connect the account again.",
        ),
        "rate_limit_exceeded": (Trouble.TEMPORARY, "TikTok asks for a short break."),
        "spam_risk_too_many_posts": (Trouble.LIMIT, _FAILED["spam_risk_too_many_posts"]),
        "reached_active_user_cap": (
            Trouble.LIMIT,
            "Your TikTok app has reached its limit for today. Try again tomorrow.",
        ),
        "spam_risk_user_banned_from_posting": (
            Trouble.REFUSED,
            _FAILED["spam_risk_user_banned_from_posting"],
        ),
        "unaudited_client_can_only_post_to_private_accounts": (
            Trouble.SETUP,
            "TikTok has not checked your app. Until then, your TikTok account must be private "
            "while you post. Change it in TikTok: Settings, Privacy, Private account.",
        ),
        "privacy_level_option_mismatch": (
            Trouble.REFUSED,
            "TikTok does not allow this choice of who can see the post. Choose again.",
        ),
    }
    if code in known:
        trouble, message = known[code]
        return SocialError(trouble, message, code=code, log_id=log_id)
    if answer.status >= 500 or answer.status == 429 or not code:
        return SocialError(
            Trouble.TEMPORARY, "TikTok is busy right now.", code=code or str(answer.status)
        )
    return SocialError(Trouble.REFUSED, "TikTok refused this post.", code=code, log_id=log_id)
