"""Instagram: posts Reels to your own professional account.

Instagram takes a file directly from a computer only through the Facebook sign-in. So your
Instagram account must be connected to a Facebook Page, and the keys of this Page are used.

A Reel needs three steps: make a container, send the bytes, publish the container. One
container can be published only once. That is what protects you from a second post.
"""

import hashlib
import hmac
import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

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

VERSION = "v27.0"
SCOPES = (
    "instagram_basic",
    "instagram_content_publish",
    "pages_show_list",
    "pages_read_engagement",
)

# Error numbers of Meta.
_SIGN_IN = {102, 190, 463, 467}
_BUSY = {1, 2, 4, 17, 32, 341, 613}
_NOT_ALLOWED = {3, 10, *range(200, 300)}
_DAILY_LIMIT = 2207042
_NOT_READY = 2207027
_CONTAINER_GONE = {2207008, 2207020}


class Instagram:
    name = PlatformName.INSTAGRAM
    publishes_by_itself = False
    upload_lasts: timedelta | None = None

    def __init__(
        self,
        app_id: str,
        app_secret: str,
        redirect: str,
        *,
        config_id: str = "",
        graph: str = "https://graph.facebook.com",
        upload: str = "https://rupload.facebook.com",
        login: str = "https://www.facebook.com",
    ) -> None:
        self._app_id, self._app_secret = app_id, app_secret
        self._redirect, self._config_id = redirect, config_id
        self._graph = f"{graph}/{VERSION}"
        self._upload = f"{upload}/ig-api-upload/{VERSION}"
        self._login = f"{login}/{VERSION}/dialog/oauth"
        self._http = Http("Instagram")

    # Signing in

    def login_address(self, state: str, verifier: str) -> str:
        # Meta has no PKCE for this kind of app. The app secret protects the short code.
        query = {
            "client_id": self._app_id,
            "redirect_uri": self._redirect,
            "state": state,
            "response_type": "code",
        }
        if self._config_id:
            query["config_id"] = self._config_id
        else:
            query["scope"] = ",".join(SCOPES)
        return f"{self._login}?{urlencode(query)}"

    def finish_login(self, code: str, verifier: str) -> list[FoundAccount]:
        first = self._token({"redirect_uri": self._redirect, "code": code})
        person = self._token({"grant_type": "fb_exchange_token", "fb_exchange_token": first})
        granted = {
            entry.get("permission")
            for entry in self._get("me/permissions", person).get("data", [])
            if entry.get("status") == "granted"
        }
        if "instagram_content_publish" not in granted:
            raise SocialError(
                Trouble.SETUP,
                "Facebook did not give the permission to publish on Instagram. Connect again and "
                "allow everything on the list.",
                code="permission_missing",
            )
        fields = "id,name,access_token,instagram_business_account{id,username,name}"
        pages = self._get("me/accounts", person, {"fields": fields, "limit": "100"})
        found = []
        for page in pages.get("data", []):
            account = page.get("instagram_business_account")
            if not account or not page.get("access_token"):
                continue
            username = str(account.get("username", ""))
            found.append(
                FoundAccount(
                    external_id=str(account["id"]),
                    name=username,
                    display_name=str(account.get("name") or username),
                    # The key of a Page has no end date. Meta can still end it, for example
                    # after a new password.
                    tokens=Tokens(access=str(page["access_token"]), person=person),
                )
            )
        if not found:
            raise SocialError(
                Trouble.SETUP,
                "No Instagram account was found. It must be a professional account (Creator or "
                "Business) that is connected to a Facebook Page, and you must select this Page.",
                code="no_account",
            )
        return found

    def refresh(self, tokens: Tokens) -> Tokens:
        return tokens

    def revoke(self, tokens: Tokens) -> None:
        self._read(self._http.ask("DELETE", f"{self._graph}/me/permissions", bearer=tokens.person))

    def _token(self, values: dict[str, str]) -> str:
        # In the body and not in the address, because addresses end up in logs.
        form = {"client_id": self._app_id, "client_secret": self._app_secret, **values}
        answer = self._http.ask("POST", f"{self._graph}/oauth/access_token", form=form)
        token = self._read(answer).get("access_token")
        if not token:
            raise SocialError(
                Trouble.SETUP, "Facebook did not finish the sign-in. Try again.", code="no_token"
            )
        return str(token)

    # Publishing

    def check(self, account: str, tokens: Tokens) -> AccountState:
        query = {"fields": "quota_usage,config"}
        data = self._get(f"{account}/content_publishing_limit", tokens.access, query).get("data")
        entry = data[0] if data else {}
        config = entry.get("config") or {}
        return AccountState(used=entry.get("quota_usage"), limit=config.get("quota_total"))

    def begin(self, account: str, tokens: Tokens, content: Content) -> Upload:
        values = {
            "media_type": "REELS",
            "upload_type": "resumable",
            "caption": content.text,
            "share_to_feed": "true" if content.share_to_feed else "false",
            "thumb_offset": str(content.cover_ms),
        }
        if content.is_ai_generated:
            values["is_ai_generated"] = "true"
        container = self._post(f"{account}/media", tokens.access, values).get("id")
        if not container:
            raise SocialError(Trouble.TEMPORARY, "Instagram did not take the video.", code="no_id")
        return Upload(id=str(container))

    def send(
        self, tokens: Tokens, upload: Upload, video: Video, first: int, progress: Progress
    ) -> None:
        headers = {
            "Authorization": f"OAuth {tokens.access}",
            "Content-Type": "application/octet-stream",
            "offset": str(first),
            "file_size": str(video.size_bytes),
        }
        with FilePart(video.path, first, video.size_bytes - first, progress) as part:
            answer = self._http.send_file("POST", f"{self._upload}/{upload.id}", headers, part)
        if answer.status == 200 and answer.body.get("success"):
            return
        if debug := answer.body.get("debug_info"):
            trouble = Trouble.TEMPORARY if debug.get("retriable") else Trouble.REFUSED
            kind = str(debug.get("type", ""))
            raise SocialError(trouble, "Instagram stopped the upload.", code=kind)
        self._read(answer)
        raise SocialError(Trouble.TEMPORARY, "Instagram stopped the upload.", code="upload")

    def look(self, tokens: Tokens, upload: Upload, video: Video) -> Remote:
        try:
            answer = self._get(
                upload.id, tokens.access, {"fields": "id,status,status_code,video_status"}
            )
        except SocialError as error:
            if error.code in {str(code) for code in _CONTAINER_GONE} | {"100"}:
                return Remote(RemoteStage.GONE, code=error.code)
            raise
        state = str(answer.get("status_code", ""))
        phase = (answer.get("video_status") or {}).get("uploading_phase") or {}
        received = int(phase.get("bytes_transferred") or 0)
        if state == "PUBLISHED":
            return Remote(RemoteStage.PUBLISHED, received=video.size_bytes)
        if state == "EXPIRED":
            # Not published within a day.
            return Remote(RemoteStage.GONE, code=state, is_certain=True)
        if state == "ERROR":
            # The text looks like "Error: Media upload has failed with error code 2207026".
            text = str(answer.get("status", ""))
            code = next((word for word in text.split() if word.strip(".").isdigit()), "").strip(".")
            return Remote(
                RemoteStage.FAILED,
                message=_EXPLAINED.get(code, "Instagram could not process the video."),
                code=code or state,
                may_repeat=code in ("2207001", "2207032", "2207053"),
            )
        if state == "FINISHED":
            return Remote(RemoteStage.READY, received=video.size_bytes)
        if phase and phase.get("status") != "complete" and received < video.size_bytes:
            return Remote(RemoteStage.UPLOADING, received=received)
        return Remote(RemoteStage.PROCESSING, received=received)

    def release(self, account: str, tokens: Tokens, upload: Upload) -> str:
        answer = self._post(f"{account}/media_publish", tokens.access, {"creation_id": upload.id})
        return str(answer.get("id", ""))

    def find_post(
        self, account: str, tokens: Tokens, post_id: str, content: Content, since: datetime
    ) -> PublishedPost:
        if post_id:
            answer = self._get(post_id, tokens.access, {"fields": "id,permalink"})
            return PublishedPost(post_id, str(answer.get("permalink", "")))
        # The answer to "publish" was lost. Look for the post among the newest ones.
        query = {"fields": "id,caption,permalink,timestamp", "limit": "10"}
        for entry in self._get(f"{account}/media", tokens.access, query).get("data", []):
            made = _read_time(str(entry.get("timestamp", "")))
            is_same = str(entry.get("caption") or "").strip() == content.text.strip()
            if is_same and made is not None and made >= since - timedelta(minutes=1):
                return PublishedPost(str(entry["id"]), str(entry.get("permalink", "")))
        return PublishedPost("")

    # Talking to Meta

    def _get(self, path: str, token: str, query: dict[str, str] | None = None) -> dict[str, Any]:
        values = {**(query or {}), "appsecret_proof": self._proof(token)}
        return self._read(
            self._http.ask("GET", f"{self._graph}/{path}", bearer=token, query=values)
        )

    def _post(self, path: str, token: str, values: dict[str, str]) -> dict[str, Any]:
        form = {**values, "appsecret_proof": self._proof(token)}
        return self._read(self._http.ask("POST", f"{self._graph}/{path}", bearer=token, form=form))

    def _proof(self, token: str) -> str:
        """Shows that the request comes from your app, and not from someone who stole a token."""
        return hmac.new(self._app_secret.encode(), token.encode(), hashlib.sha256).hexdigest()

    def _read(self, answer: Answer) -> dict[str, Any]:
        error = answer.body.get("error")
        if answer.status < 400 and not error:
            return answer.body
        error = error if isinstance(error, dict) else {}
        code, detail = int(error.get("code") or 0), int(error.get("error_subcode") or 0)
        log_id = str(error.get("fbtrace_id", ""))
        logger.warning(
            "Instagram refused a request",
            extra={"status": answer.status, "code": code, "detail": detail, "log_id": log_id},
        )
        trouble, message = _explain(answer.status, code, detail, bool(error.get("is_transient")))
        # Meta writes some explanations for people. They are more exact than ours.
        if trouble in (Trouble.REFUSED, Trouble.SETUP) and error.get("error_user_msg"):
            message = str(error["error_user_msg"])
        raise SocialError(
            trouble, message, code=str(detail or code or answer.status), log_id=log_id
        )


_EXPLAINED = {
    "2207001": "Instagram had a problem of its own.",
    "2207026": "Instagram does not accept the format of this video.",
    "2207032": "Instagram could not make the post.",
    "2207050": "Your Instagram account is restricted. Open Instagram and follow its hints.",
    "2207051": "Instagram blocked this post, because it looks like spam to them.",
    "2207053": "Instagram had an unknown problem with the upload.",
}


def _explain(status: int, code: int, detail: int, is_transient: bool) -> tuple[Trouble, str]:
    if detail == _DAILY_LIMIT or code == 9:
        return Trouble.LIMIT, "Instagram allows no more posts today. Try again tomorrow."
    if detail == _NOT_READY:
        return Trouble.TEMPORARY, "Instagram is still busy with the video."
    if code in _SIGN_IN or status == 401:
        return Trouble.RECONNECT, "Instagram wants you to sign in again."
    if is_transient or code in _BUSY or status >= 500 or status == 429:
        return Trouble.TEMPORARY, "Instagram is busy right now."
    if code in _NOT_ALLOWED:
        return Trouble.RECONNECT, (
            "Instagram did not allow this. Connect the account again and allow everything on the "
            "list."
        )
    if str(detail) in _EXPLAINED:
        return Trouble.REFUSED, _EXPLAINED[str(detail)]
    return Trouble.REFUSED, "Instagram refused this post."


def _read_time(text: str) -> datetime | None:
    # Meta writes "2026-12-29T14:30:00+0000", without a colon in the zone.
    for shape in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S.%f%z"):
        try:
            return datetime.strptime(text, shape).astimezone(UTC)
        except ValueError:
            continue
    return None
