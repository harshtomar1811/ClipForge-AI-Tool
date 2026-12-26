"""Nothing here contacts YouTube. A stand-in replaces yt-dlp where a download is needed."""

from pathlib import Path
from typing import Any

import pytest
import yt_dlp

from clipforge.engines.errors import EngineError
from clipforge.engines.media.tools import Tools
from clipforge.engines.media.youtube import download_video, explain_failure, find_video_id

ID = "dQw4w9WgXcQ"


@pytest.mark.parametrize(
    "link",
    [
        f"https://www.youtube.com/watch?v={ID}",
        f"https://youtu.be/{ID}?si=abc&t=42",
        f"https://m.youtube.com/watch?app=desktop&v={ID}",
        f"https://www.youtube.com/shorts/{ID}",
        f"https://www.youtube.com/live/{ID}?feature=share",
        f"  youtube.com/watch?v={ID}  ",
        # A video opened from a playlist is still one video.
        f"https://www.youtube.com/watch?v={ID}&list=PL123&index=4",
    ],
)
def test_links_to_one_video(link: str) -> None:
    assert find_video_id(link) == ID


@pytest.mark.parametrize(
    ("link", "code"),
    [
        ("https://www.youtube.com/playlist?list=PL123", "playlist_link"),
        ("https://www.youtube.com/@channel", "channel_link"),
        ("https://www.youtube.com/channel/UC123/videos", "channel_link"),
        ("https://www.youtube.com/", "no_video_in_link"),
        ("https://www.youtube.com/watch?v=tooshort", "no_video_in_link"),
        ("https://vimeo.com/123456", "not_youtube"),
        (f"https://youtube.com.evil.example/watch?v={ID}", "not_youtube"),
        (f"https://youtube.com@127.0.0.1/watch?v={ID}", "not_youtube"),
        ("http://127.0.0.1:6379/", "not_youtube"),
        ("file:///C:/Windows/win.ini", "not_youtube"),
        ("https://[broken", "not_youtube"),
        ("", "not_youtube"),
    ],
)
def test_other_links_say_what_is_wrong(link: str, code: str) -> None:
    with pytest.raises(EngineError) as caught:
        find_video_id(link)
    assert caught.value.code == code


@pytest.mark.parametrize(
    ("text", "code", "retryable"),
    [
        ("ERROR: [youtube] geodrmABCDE: Private video. Sign in if", "video_private", False),
        ("[youtube] x: Sign in to confirm you're not a bot", "sign_in_needed", False),
        ("[youtube] x: Video unavailable", "video_unavailable", False),
        ("<urlopen error [Errno 11001] getaddrinfo failed>", "network_problem", True),
        ("HTTP Error 503: Service Unavailable", "network_problem", True),
        ("[youtube] geodrmABCDE: nsig extraction failed", "download_failed", False),
    ],
)
def test_download_errors_are_explained(text: str, code: str, retryable: bool) -> None:
    error = explain_failure(text)
    assert (error.code, error.retryable) == (code, retryable)


class FakeDownloader:
    """Behaves like yt_dlp.YoutubeDL, with an answer chosen by the test."""

    info: dict[str, Any]
    options: dict[str, Any]

    def __init__(self, options: dict[str, Any]) -> None:
        type(self).options = options

    def __enter__(self) -> "FakeDownloader":
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def extract_info(self, address: str, *, download: bool) -> dict[str, Any]:
        assert (address, download) == (f"https://www.youtube.com/watch?v={ID}", False)
        return self.info

    def process_ie_result(self, info: dict[str, Any], *, download: bool) -> None:
        report = self.options["progress_hooks"][0]
        for size in (1000, 100):  # Picture, then sound.
            for done in (0, size // 2, size):
                report({"status": "downloading", "downloaded_bytes": done, "total_bytes": size})
            report({"status": "finished"})
        folder = Path(self.options["outtmpl"]["default"]).parent
        (folder / "video.mp4").write_bytes(b"video")


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> type[FakeDownloader]:
    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeDownloader)
    FakeDownloader.info = {"title": "मेरा video", "filesize_approx": 1000}
    return FakeDownloader


def _download(folder: Path, progress: list[float]) -> Any:
    return download_video(
        Tools(),
        ID,
        folder,
        max_height=1080,
        max_bytes=10_000,
        on_progress=lambda fraction, _: progress.append(fraction),
    )


def test_a_download_returns_the_file_and_only_moves_forward(
    fake: type[FakeDownloader], tmp_path: Path
) -> None:
    progress: list[float] = []
    download = _download(tmp_path / "new", progress)
    assert (download.path.name, download.title) == ("video.mp4", "मेरा video")
    assert progress == sorted(progress)
    assert 0.9 < progress[-1] < 1
    # No account and no cookies, one video, and only from YouTube.
    assert fake.options["noplaylist"] is True
    assert fake.options["allowed_extractors"] == ["youtube"]
    assert not {"cookiefile", "cookiesfrombrowser", "username"} & set(fake.options)


@pytest.mark.parametrize(
    ("info", "code"),
    [
        ({"is_live": True}, "live_video"),
        ({"live_status": "is_upcoming"}, "live_video"),
        ({"filesize_approx": 50_000}, "video_too_large"),
    ],
)
def test_unfit_videos_are_refused_before_the_download(
    fake: type[FakeDownloader], tmp_path: Path, info: dict[str, Any], code: str
) -> None:
    fake.info = info
    with pytest.raises(EngineError) as caught:
        _download(tmp_path, [])
    assert caught.value.code == code
    assert list(tmp_path.iterdir()) == []
