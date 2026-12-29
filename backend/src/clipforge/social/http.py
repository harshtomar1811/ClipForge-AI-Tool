"""Sends requests to platforms. Tokens never reach a log or an error message."""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, Self

import requests

from clipforge.social.types import Progress, SocialError, Trouble

logger = logging.getLogger(__name__)

CONNECT_SECONDS = 10
ANSWER_SECONDS = 60
# After the last byte, a platform can need a while before it answers.
UPLOAD_ANSWER_SECONDS = 180


@dataclass(frozen=True, slots=True)
class Answer:
    status: int
    body: dict[str, Any]


def _keep_headers(request: requests.PreparedRequest) -> requests.PreparedRequest:
    """Without this, `requests` could replace our header by a password from a .netrc file."""
    return request


class Http:
    def __init__(self, platform: str) -> None:
        self.platform = platform
        self._session = requests.Session()

    def ask(
        self,
        method: str,
        address: str,
        *,
        bearer: str = "",
        query: Mapping[str, str] | None = None,
        form: Mapping[str, str] | None = None,
        json: Mapping[str, Any] | None = None,
    ) -> Answer:
        headers = {"Authorization": f"Bearer {bearer}"} if bearer else {}
        return self._send(
            method,
            address,
            headers=headers,
            params=query,
            data=form,
            json=json,
            timeout=(CONNECT_SECONDS, ANSWER_SECONDS),
        )

    def send_file(
        self, method: str, address: str, headers: Mapping[str, str], part: "FilePart"
    ) -> Answer:
        return self._send(
            method,
            address,
            headers=dict(headers),
            data=part,
            timeout=(CONNECT_SECONDS, UPLOAD_ANSWER_SECONDS),
        )

    def _send(self, method: str, address: str, **options: Any) -> Answer:
        try:
            response = self._session.request(
                method,
                address,
                auth=_keep_headers,
                # A redirect could carry the token to another address.
                allow_redirects=False,
                **options,
            )
        except requests.RequestException as error:
            # The text of this error holds the whole address, so only its kind is kept.
            logger.warning(
                "A platform did not answer",
                extra={"platform": self.platform, "reason": type(error).__name__},
            )
            raise SocialError(
                Trouble.TEMPORARY,
                f"{self.platform} did not answer. Check your internet connection.",
                code="no_answer",
            ) from None
        try:
            body = response.json() if response.content else {}
        except ValueError:
            body = {}
        return Answer(response.status_code, body if isinstance(body, dict) else {})


class FilePart:
    """A piece of a file that is read while it is sent, so it never fills the memory."""

    def __init__(self, path: Path, first: int, length: int, progress: Progress) -> None:
        self._file = path.open("rb")
        self._file.seek(first)
        self._first, self._length, self._progress = first, length, progress
        self._sent = 0

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._file.close()

    def __len__(self) -> int:
        return self._length

    def read(self, size: int = -1) -> bytes:
        left = self._length - self._sent
        data = self._file.read(left if size < 0 else min(size, left))
        self._sent += len(data)
        self._progress(self._first + self._sent)
        return data
