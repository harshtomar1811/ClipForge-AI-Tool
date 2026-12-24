from pathlib import Path

import pytest
from pydantic import ValidationError

from clipforge.core.config import Settings


def test_defaults_use_sqlite_inside_the_data_folder(settings: Settings) -> None:
    expected = (settings.data_dir / "db" / "clipforge.db").as_posix()
    assert settings.resolved_database_url == f"sqlite:///{expected}"


def test_a_configured_database_wins() -> None:
    url = "postgresql+psycopg://user@localhost/clipforge"
    assert Settings(database_url=url).resolved_database_url == url


def test_the_data_folder_must_be_a_full_path() -> None:
    with pytest.raises(ValidationError, match="full path"):
        Settings(data_dir=Path("relative/folder"))


def test_the_api_cannot_be_opened_to_the_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLIPFORGE_API_HOST", "0.0.0.0")  # noqa: S104
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.parametrize(
    ("folder", "synced"),
    [
        ("/home/harsh/OneDrive/Desktop/data", True),
        ("/home/harsh/OneDrive - College/data", True),
        ("/home/harsh/Dropbox/data", True),
        ("/home/harsh/ClipForgeData", False),
    ],
)
def test_synced_folders_are_recognised(folder: str, synced: bool) -> None:
    # `resolve` adds a drive letter on Windows, which makes the path absolute there.
    assert Settings(data_dir=Path(folder).resolve()).data_dir_is_synced is synced
