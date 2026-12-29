"""A stand-in for Instagram and TikTok, for tests without the internet.

It speaks like the official pages describe, and it remembers what became public. A test can
make it slow, let it refuse something, cut the connection, or lose an answer.
"""

import hashlib
import hmac
import json
import re
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

META = {"client_id": "meta-app", "client_secret": "meta-secret-1234567890"}
TIKTOK = {"client_key": "tiktok-app", "client_secret": "tiktok-secret-1234567890"}
PAGE_TOKEN = "EAAPageTokenOfTheTestPage000000000"
PERSON_TOKEN = "EAAPersonTokenLongLived0000000000"


@dataclass
class FakeUpload:
    id: str
    platform: str
    size: int
    text: str
    wish: dict[str, Any]
    data: bytearray = field(default_factory=bytearray)
    looks: int = 0
    is_published: bool = False
    is_expired: bool = False
    failure: str = ""
    post_id: str = ""

    @property
    def is_complete(self) -> bool:
        return len(self.data) >= self.size


@dataclass
class FakePlatforms:
    url: str = ""
    uploads: dict[str, FakeUpload] = field(default_factory=dict)
    requests: list[tuple[str, str]] = field(default_factory=list)
    # What should go wrong. Every entry is used up by the request that it hits.
    troubles: list[tuple[str, str]] = field(default_factory=list)
    # How often the answer "still busy" comes before a video is ready.
    busy_looks: int = 1
    # Bytes after which the connection is cut, once.
    cut_after: int | None = None
    # Hang up instead of saying no. Windows does the same to an answer that comes too early.
    is_abrupt: bool = False
    # How often TikTok still counts too few bytes, although everything has arrived.
    late_counts: int = 0
    # A pause for each piece of an upload.
    slow_seconds: float = 0.0
    used_posts: int = 0
    access: str = "act.first"
    refresh: str = "rft.first"
    refreshes: int = 0
    is_revoked: bool = False
    permissions: tuple[str, ...] = ("instagram_basic", "instagram_content_publish")
    has_instagram: bool = True
    is_private: bool = True
    challenges: dict[str, str] = field(default_factory=dict)
    lock: threading.RLock = field(default_factory=threading.RLock)

    @property
    def published(self) -> list[FakeUpload]:
        """Everything that people could see now. The most important list of all tests."""
        return [upload for upload in self.uploads.values() if upload.is_published]

    def fail_next(self, path: str, how: str) -> None:
        """`how`: "cut" the connection, "lose" the answer after doing it, or an error name."""
        self.troubles.append((path, how))

    def take_trouble(self, path: str) -> str:
        with self.lock:
            for index, (part, how) in enumerate(self.troubles):
                if part in path:
                    del self.troubles[index]
                    return how
        return ""

    def count(self, path: str) -> int:
        return sum(path in asked for _, asked in self.requests)


class _Handler(BaseHTTPRequestHandler):
    server: "_Server"
    protocol_version = "HTTP/1.1"

    def log_message(self, *_: Any) -> None:
        pass

    # Reading and answering

    def _handle(self, method: str) -> None:
        fake = self.server.fake
        address = urlsplit(self.path)
        with fake.lock:
            fake.requests.append((method, address.path))
        query = {key: values[0] for key, values in parse_qs(address.query).items()}
        trouble = fake.take_trouble(address.path)
        if trouble == "cut":
            self._cut()
            return
        if "/ig-api-upload/" in address.path or address.path.startswith("/upload/"):
            self._receive(address.path)
            return
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length)
        kind = self.headers.get("Content-Type", "")
        values: dict[str, Any] = dict(query)
        if "json" in kind and body:
            values |= json.loads(body)
        elif body:
            values |= {key: found[0] for key, found in parse_qs(body.decode()).items()}
        status, answer = self._route(method, address.path, values, trouble)
        if trouble == "lose":
            self._cut()
            return
        if isinstance(answer, str):
            self.send_response(302)
            self.send_header("Location", answer)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._answer(status, answer)

    def _answer(self, status: int, answer: dict[str, Any]) -> None:
        data = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _cut(self) -> None:
        self.close_connection = True
        self.connection.close()

    def do_GET(self) -> None:
        self._handle("GET")

    def do_POST(self) -> None:
        self._handle("POST")

    def do_PUT(self) -> None:
        self._handle("PUT")

    def do_DELETE(self) -> None:
        self._handle("DELETE")

    # The two platforms

    def _route(
        self, method: str, path: str, values: dict[str, Any], trouble: str
    ) -> tuple[int, dict[str, Any] | str]:
        if path.startswith("/v2/"):
            return self._tiktok(path, values, trouble)
        return self._instagram(method, re.sub(r"^/v\d+\.\d+/", "", path), values, trouble)

    # Instagram

    def _instagram(
        self, method: str, path: str, values: dict[str, Any], trouble: str
    ) -> tuple[int, dict[str, Any] | str]:
        fake = self.server.fake
        if path == "dialog/oauth":
            assert values["client_id"] == META["client_id"]
            back = {"code": "meta-code", "state": values["state"]}
            return 302, f"{values['redirect_uri']}?{urlencode(back)}"
        if path == "oauth/access_token":
            if values.get("client_secret") != META["client_secret"]:
                return self._meta_error(1, "Error validating client secret.", status=400)
            if "fb_exchange_token" in values:
                return 200, {"access_token": PERSON_TOKEN, "expires_in": 5_183_944}
            if values.get("code") != "meta-code":
                return self._meta_error(100, "This code was used before.", status=400)
            # You gave the permission once more.
            fake.is_revoked = False
            return 200, {"access_token": "EAAShortLived00000000000000", "expires_in": 3_600}
        token = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if fake.is_revoked or token not in (PAGE_TOKEN, PERSON_TOKEN):
            return self._meta_error(190, "Error validating access token.", status=401)
        if method != "DELETE":
            proof = hmac.new(META["client_secret"].encode(), token.encode(), hashlib.sha256)
            assert values["appsecret_proof"] == proof.hexdigest()
        if trouble and trouble != "lose":
            code, detail = {
                "busy": (2, 0),
                "limit": (9, 2207042),
                "spam": (4_279_009, 2207051),
                "sign_in": (190, 0),
            }[trouble]
            return self._meta_error(code, trouble, detail)
        if path == "me/permissions" and method == "DELETE":
            fake.is_revoked = True
            return 200, {"success": True}
        if path == "me/permissions":
            data = [{"permission": name, "status": "granted"} for name in fake.permissions]
            return 200, {"data": data}
        if path == "me/accounts":
            page: dict[str, Any] = {"id": "1", "name": "My Page", "access_token": PAGE_TOKEN}
            if fake.has_instagram:
                page["instagram_business_account"] = {
                    "id": "17841",
                    "username": "harsh.clips",
                    "name": "Harsh Clips",
                }
            return 200, {"data": [page]}
        if path == "17841/content_publishing_limit":
            entry = {"quota_usage": fake.used_posts, "config": {"quota_total": 100}}
            return 200, {"data": [entry]}
        if path == "17841/media" and method == "POST":
            assert values["media_type"] == "REELS" and values["upload_type"] == "resumable"
            upload = FakeUpload(uuid.uuid4().hex, "instagram", -1, values["caption"], values)
            upload.size = 1 << 60
            fake.uploads[upload.id] = upload
            return 200, {"id": upload.id, "uri": "https://example.invalid/"}
        if path == "17841/media":
            return 200, {
                "data": [
                    {
                        "id": upload.post_id,
                        "caption": upload.text,
                        "permalink": f"https://www.instagram.com/reel/{upload.post_id}/",
                        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S+0000", time.gmtime()),
                    }
                    for upload in reversed(fake.published)
                ]
            }
        if path == "17841/media_publish":
            upload = fake.uploads[values["creation_id"]]
            if upload.is_published:
                return self._meta_error(9007, "Already published.", 2207032)
            if not upload.is_complete:
                return self._meta_error(9007, "Not ready.", 2207027)
            upload.is_published, upload.post_id = True, f"179{len(fake.published) + 1}"
            return 200, {"id": upload.post_id}
        if path in fake.uploads:
            return 200, self._container(fake.uploads[path])
        for upload in fake.published:
            if path == upload.post_id:
                link = f"https://www.instagram.com/reel/{path}/"
                return 200, {"id": path, "permalink": link}
        return self._meta_error(100, "Object does not exist.", 33, status=400)

    def _container(self, upload: FakeUpload) -> dict[str, Any]:
        done = {"status": "complete", "bytes_transferred": len(upload.data)}
        part = {"status": "in_progress", "bytes_transferred": len(upload.data)}
        if upload.is_expired:
            return {"id": upload.id, "status_code": "EXPIRED", "status": "Expired"}
        if upload.is_published:
            return {"id": upload.id, "status_code": "PUBLISHED", "status": "Published"}
        if upload.failure:
            text = f"Error: Media upload has failed with error code {upload.failure}"
            return {"id": upload.id, "status_code": "ERROR", "status": text}
        if not upload.is_complete:
            return {
                "id": upload.id,
                "status_code": "IN_PROGRESS",
                "video_status": {"uploading_phase": part},
            }
        upload.looks += 1
        state = "FINISHED" if upload.looks > self.server.fake.busy_looks else "IN_PROGRESS"
        return {
            "id": upload.id,
            "status_code": state,
            "video_status": {"uploading_phase": done},
        }

    @staticmethod
    def _meta_error(
        code: int, message: str, detail: int = 0, *, status: int = 400
    ) -> tuple[int, dict[str, Any]]:
        error = {
            "message": message,
            "code": code,
            "error_subcode": detail,
            "fbtrace_id": "AbCdEfG",
            "is_transient": code == 2,
        }
        return status, {"error": error}

    # TikTok

    def _tiktok(
        self, path: str, values: dict[str, Any], trouble: str
    ) -> tuple[int, dict[str, Any] | str]:
        fake = self.server.fake
        if path == "/v2/auth/authorize/":
            assert values["client_key"] == TIKTOK["client_key"]
            fake.challenges["tiktok-code"] = values["code_challenge"]
            back = {"code": "tiktok-code", "state": values["state"], "scopes": values["scope"]}
            return 302, f"{values['redirect_uri']}?{urlencode(back)}"
        if path == "/v2/oauth/token/":
            return self._tiktok_token(values)
        if path == "/v2/oauth/revoke/":
            fake.is_revoked = True
            return 200, {}
        token = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if fake.is_revoked or token != fake.access:
            return self._tiktok_answer("access_token_invalid", status=401)
        if trouble and trouble != "lose":
            return self._tiktok_answer(trouble, status=500 if trouble == "internal_error" else 403)
        if path.endswith("/creator_info/query/"):
            options = ["FOLLOWER_OF_CREATOR", "MUTUAL_FOLLOW_FRIENDS", "SELF_ONLY"]
            return self._tiktok_answer(
                data={
                    "creator_username": "harsh.clips",
                    "creator_nickname": "Harsh Clips",
                    "privacy_level_options": options,
                    "comment_disabled": False,
                    "duet_disabled": True,
                    "stitch_disabled": True,
                    "max_video_post_duration_sec": 600,
                }
            )
        if path.endswith("/video/init/"):
            if not fake.is_private:
                return self._tiktok_answer(
                    "unaudited_client_can_only_post_to_private_accounts", status=403
                )
            source, info = values["source_info"], values["post_info"]
            assert source["total_chunk_count"] == source["video_size"] // source["chunk_size"]
            upload = FakeUpload(
                f"v_pub_file~v2.{len(fake.uploads)}",
                "tiktok",
                source["video_size"],
                info["title"],
                info,
            )
            fake.uploads[upload.id] = upload
            address = f"{fake.url}/upload/{upload.id}?upload_token=very-secret-upload-token"
            return self._tiktok_answer(data={"publish_id": upload.id, "upload_url": address})
        if path.endswith("/status/fetch/"):
            upload = fake.uploads.get(values["publish_id"])
            if upload is None:
                return self._tiktok_answer("invalid_publish_id", status=400)
            return self._tiktok_answer(data=self._tiktok_state(upload))
        raise AssertionError(path)

    def _tiktok_state(self, upload: FakeUpload) -> dict[str, Any]:
        base = {"uploaded_bytes": len(upload.data)}
        if upload.failure:
            return {**base, "status": "FAILED", "fail_reason": upload.failure}
        if upload.is_complete and self.server.fake.late_counts:
            self.server.fake.late_counts -= 1
            return {"uploaded_bytes": 0, "status": "PROCESSING_UPLOAD"}
        if not upload.is_complete:
            return {**base, "status": "PROCESSING_UPLOAD"}
        upload.looks += 1
        if upload.looks <= self.server.fake.busy_looks:
            return {**base, "status": "PROCESSING_UPLOAD"}
        return {**base, "status": "PUBLISH_COMPLETE"}

    def _tiktok_token(self, values: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        fake = self.server.fake
        if values.get("client_secret") != TIKTOK["client_secret"]:
            return 401, {"error": "invalid_client", "error_description": "", "log_id": "1"}
        if values["grant_type"] == "refresh_token":
            if values["refresh_token"] != fake.refresh or fake.is_revoked:
                return 400, {"error": "invalid_grant", "error_description": "", "log_id": "2"}
            fake.refreshes += 1
            fake.access, fake.refresh = f"act.{fake.refreshes}", f"rft.{fake.refreshes}"
        else:
            verifier = hashlib.sha256(values["code_verifier"].encode()).hexdigest()
            if fake.challenges.pop(values["code"], None) != verifier:
                return 400, {"error": "invalid_grant", "error_description": "", "log_id": "3"}
            fake.is_revoked = False
        return 200, {
            "access_token": fake.access,
            "refresh_token": fake.refresh,
            "expires_in": 86_400,
            "refresh_expires_in": 31_536_000,
            "open_id": "open-1",
            "scope": "user.info.basic,video.publish",
            "token_type": "Bearer",
        }

    @staticmethod
    def _tiktok_answer(
        code: str = "ok", data: dict[str, Any] | None = None, *, status: int = 200
    ) -> tuple[int, dict[str, Any]]:
        return status, {"data": data or {}, "error": {"code": code, "message": "", "log_id": "L1"}}

    # Uploads

    def _receive(self, path: str) -> None:
        fake = self.server.fake
        upload = fake.uploads.get(path.rsplit("/", 1)[1])
        length = int(self.headers["Content-Length"])
        if upload is None or upload.is_expired:
            self._refuse(403, length)
            return
        if upload.platform == "instagram":
            assert self.headers["Authorization"] == f"OAuth {PAGE_TOKEN}"
            upload.size, first = int(self.headers["file_size"]), int(self.headers["offset"])
        else:
            found = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", self.headers["Content-Range"])
            assert found and int(found[3]) == upload.size
            first = int(found[1])
        if first != len(upload.data):
            self._refuse(416, length)
            return
        left = length
        while left:
            block = self.rfile.read(min(left, 65_536))
            if not block:
                return
            if fake.slow_seconds:
                time.sleep(fake.slow_seconds)
            left -= len(block)
            with fake.lock:
                upload.data += block
                if fake.cut_after is not None and len(upload.data) >= fake.cut_after:
                    fake.cut_after = None
                    # The last byte has arrived, only our answer has not.
                    upload.is_published = upload.is_complete and upload.platform == "tiktok"
                    self._cut()
                    return
        if upload.is_complete and upload.platform == "tiktok" and not upload.failure:
            # No second word is needed: with the last byte, the video is public.
            upload.is_published = True
        if fake.take_trouble("after " + path) == "lose":
            self._cut()
            return
        status = 201 if upload.is_complete else 206
        self._answer(200 if upload.platform == "instagram" else status, {"success": True})

    def _refuse(self, status: int, length: int) -> None:
        """Say no to a piece, after reading it. Otherwise Windows throws our answer away."""
        if self.server.fake.is_abrupt:
            self._cut()
            return
        while length > 0 and (block := self.rfile.read(min(length, 65_536))):
            length -= len(block)
        self.close_connection = True
        self._answer(status, {})


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, fake: FakePlatforms) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.fake = fake


@contextmanager
def run_fake_platforms() -> Iterator[FakePlatforms]:
    fake = FakePlatforms()
    server = _Server(fake)
    fake.url = f"http://127.0.0.1:{server.server_address[1]}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield fake
    finally:
        server.shutdown()
        server.server_close()
