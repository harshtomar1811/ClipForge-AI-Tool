"""The parts of publishing that need no platform: rules, keys, and pieces of a file."""

import json
import logging
from pathlib import Path
from typing import Any

import keyring
import pytest
from cryptography.fernet import Fernet
from keyring.backend import KeyringBackend
from keyring.errors import NoKeyringError
from pydantic import SecretStr

from clipforge.core.config import Settings
from clipforge.core.logging import JsonFormatter
from clipforge.social.http import FilePart
from clipforge.social.registry import find_platform, read_setup
from clipforge.social.rules import count_letters, find_text_problems, find_video_problems
from clipforge.social.tiktok import PIECE_BYTES, TikTok, plan_pieces
from clipforge.social.types import PlatformName, SocialError, Tokens, Trouble, Video
from clipforge.social.vault import Vault

YOUTUBE, INSTAGRAM, TIKTOK = PlatformName


def _video(**changes: Any) -> Video:
    values = {"width": 1080, "height": 1920, "rate": 25.0, "length_ms": 40_000, "size_bytes": 5}
    return Video(path=Path("clip.mp4"), **{**values, **changes})


# Rules


def test_letters_are_counted_as_the_platform_counts_them() -> None:
    assert count_letters(INSTAGRAM, "नमस्ते") == 6
    assert count_letters(YOUTUBE, "नमस्ते") == 18
    # A picture sign needs two places at TikTok.
    assert (count_letters(TIKTOK, "ok🎉"), count_letters(INSTAGRAM, "ok🎉")) == (4, 3)


@pytest.mark.parametrize(
    ("platform", "title", "text", "problem"),
    [
        (YOUTUBE, "", "", "The title is missing."),
        (YOUTUBE, "a" * 101, "", "The title has 101 of 100 letters."),
        (YOUTUBE, "a <b>", "", "YouTube does not allow the signs < and >."),
        (YOUTUBE, "a", "न" * 1_667, "The text is too long: 5,001 of 5,000."),
        (INSTAGRAM, "", "a" * 2_201, "The text is too long: 2,201 of 2,200."),
        (INSTAGRAM, "", "#a " * 31, "Too many hashtags: 31 of 30."),
        (INSTAGRAM, "", "@a " * 21, "Too many names with @: 21 of 20."),
        (TIKTOK, "", "🎉" * 1_101, "The text is too long: 2,202 of 2,200."),
    ],
)
def test_texts_that_a_platform_refuses(
    platform: PlatformName, title: str, text: str, problem: str
) -> None:
    assert find_text_problems(platform, title, text) == [problem]


def test_texts_at_the_limit_are_allowed() -> None:
    assert find_text_problems(YOUTUBE, "a" * 100, "a" * 5_000) == []
    assert find_text_problems(INSTAGRAM, "", "#a " * 30 + "@b " * 20) == []


@pytest.mark.parametrize(
    ("platform", "changes", "words"),
    [
        (INSTAGRAM, {"width": 2160}, "Full HD"),
        (INSTAGRAM, {"size_bytes": 301 * 1024**2}, "301 MB"),
        (INSTAGRAM, {"length_ms": 2_900}, "shorter than 3 seconds"),
        (INSTAGRAM, {"rate": 15.0}, "15 pictures a second"),
        (TIKTOK, {"length_ms": 601_000}, "longer than 10 minutes"),
        (YOUTUBE, {"length_ms": 181_000}, "longer than 3 minutes"),
    ],
)
def test_videos_that_a_platform_refuses(
    platform: PlatformName, changes: dict[str, Any], words: str
) -> None:
    (problem,) = find_video_problems(platform, _video(**changes))
    assert words in problem


def test_a_normal_export_is_fine_everywhere() -> None:
    for platform in PlatformName:
        for rate in (24_000 / 1_001, 25.0, 30.0, 60_000 / 1_001, 60.0):
            assert find_video_problems(platform, _video(rate=rate)) == []
    assert find_video_problems(TIKTOK, _video(width=2160, height=3840)) == []


# Keys


class _Memory(KeyringBackend):
    """A Credential Manager for one test."""

    priority = 1.0  # type: ignore[assignment]

    def __init__(self) -> None:
        super().__init__()
        self.entries: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.entries.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.entries[service, username] = password

    def delete_password(self, service: str, username: str) -> None:
        del self.entries[service, username]


@pytest.fixture
def manager(monkeypatch: pytest.MonkeyPatch) -> _Memory:
    memory = _Memory()
    monkeypatch.setattr(keyring, "get_password", memory.get_password)
    monkeypatch.setattr(keyring, "set_password", memory.set_password)
    return memory


@pytest.fixture
def windows(settings: Settings) -> Settings:
    """Settings as on your laptop: no key in a file."""
    return settings.model_copy(update={"token_key": SecretStr("")})


def test_the_key_lies_in_the_credential_manager(windows: Settings, manager: _Memory) -> None:
    tokens = Tokens(access="secret-access", refresh="secret-refresh")
    locked = Vault(windows).lock(tokens)
    assert "secret" not in locked
    assert Vault(windows).open(locked) == tokens
    ((service, _), key) = next(iter(manager.entries.items()))
    assert service == "ClipForge AI"
    Fernet(key)
    # The same key serves every account, and a second process finds it.
    Vault(windows).lock(tokens)
    assert len(manager.entries) == 1


def test_a_missing_or_wrong_key_asks_you_to_connect_again(
    windows: Settings, manager: _Memory
) -> None:
    locked = Vault(windows).lock(Tokens(access="a"))
    entry = next(iter(manager.entries))
    manager.entries[entry] = Fernet.generate_key().decode()
    with pytest.raises(SocialError, match="Connect the account again") as error:
        Vault(windows).open(locked)
    assert error.value.trouble == Trouble.RECONNECT
    del manager.entries[entry]
    with pytest.raises(SocialError, match="Credential Manager"):
        Vault(windows).open(locked)
    # Reading never makes a new key.
    assert manager.entries == {}


def test_without_a_safe_place_nothing_is_saved(
    windows: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: str) -> None:
        raise NoKeyringError("no backend")

    monkeypatch.setattr(keyring, "get_password", fail)
    with pytest.raises(SocialError, match="no safe place for keys") as error:
        Vault(windows).lock(Tokens(access="a"))
    assert error.value.trouble == Trouble.SETUP


def test_tokens_do_not_show_themselves() -> None:
    tokens = Tokens(access="secret-access", refresh="secret-refresh", person="secret-person")
    assert "secret" not in repr(tokens)


@pytest.mark.parametrize(
    "text",
    [
        "Authorization: Bearer EAAsecret123",
        "Authorization: OAuth EAAsecret1234567890123",
        "GET /oauth/access_token?client_id=1&client_secret=EAAsecret&fb_exchange_token=EAAsecret",
        "https://open-upload.tiktokapis.com/video/?upload_id=7&upload_token=EAAsecret",
        "code_verifier=EAAsecret&code=EAAsecret&state=EAAsecret",
        "refresh_token=EAAsecret",
    ],
)
def test_secrets_are_hidden_in_logs(text: str) -> None:
    record = logging.LogRecord("a", logging.INFO, "f", 1, "Asked: %s", (text,), None)
    record.address = text
    line = JsonFormatter().format(record)
    assert "EAAsecret" not in line
    assert "[hidden]" in json.loads(line)["message"]


# Setting up


def test_nothing_in_clipforge_uploads_to_youtube(settings: Settings) -> None:
    """You chose pasted links. YouTube allows one or the other, never both."""
    assert not read_setup(settings, YOUTUBE).can_connect
    with pytest.raises(SocialError, match="upload them yourself"):
        find_platform(settings, YOUTUBE)
    source = Path(__file__).parents[2] / "src"
    for file in source.rglob("*.py"):
        text = file.read_text(encoding="utf-8")
        assert "googleapis.com" not in text, file


@pytest.mark.parametrize("address", ["https://example.com", "http://192.168.1.5:80", "ftp://x"])
def test_the_test_server_can_only_be_this_computer(
    address: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLIPFORGE_SOCIAL_TEST_SERVER", address)
    with pytest.raises(ValueError, match=r"http://127\.0\.0\.1"):
        Settings()


# Files


@pytest.mark.parametrize(
    "size", [1, 5_000_000, PIECE_BYTES, 2 * PIECE_BYTES - 1, 2 * PIECE_BYTES, 50_000_123, 10**9]
)
def test_pieces_follow_the_rules_of_tiktok(size: int) -> None:
    piece, count = plan_pieces(size)
    # The rule of TikTok: the number is the size divided by the piece, rounded down.
    assert count == size // piece
    last = size - piece * (count - 1)
    assert 1 <= count <= 1_000
    assert last <= 128_000_000
    if count > 1:
        assert 5 * 1024**2 <= piece <= 64_000_000


@pytest.mark.parametrize(
    ("address", "is_trusted"),
    [
        ("https://open-upload.tiktokapis.com/video/?id=1", True),
        ("http://open-upload.tiktokapis.com/video/", False),
        ("https://tiktokapis.com.example.com/", False),
        ("https://eviltiktokapis.com/", False),
        ("", False),
    ],
)
def test_a_video_goes_only_to_tiktok(address: str, is_trusted: bool) -> None:
    assert TikTok("key", "secret", "http://127.0.0.1/")._is_trusted(address) is is_trusted


def test_a_part_of_a_file_is_read_in_small_steps(tmp_path: Path) -> None:
    path = tmp_path / "video.mp4"
    path.write_bytes(bytes(range(200)))
    sent: list[int] = []
    with FilePart(path, 50, 100, sent.append) as part:
        assert len(part) == 100
        data = b"".join(iter(lambda: part.read(30), b""))
    assert data == bytes(range(50, 150))
    assert sent[:4] == [80, 110, 140, 150]
