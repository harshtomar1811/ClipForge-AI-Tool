"""Application settings.

Every setting has a safe default, can be changed in the `.env` file, and is
checked once when a process starts. A wrong value stops the program with a clear
message instead of causing a strange failure an hour later.
"""

import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/src/clipforge/core/config.py -> the repository root is four folders up.
REPOSITORY_ROOT = Path(__file__).resolve().parents[4]
BACKEND_ROOT = REPOSITORY_ROOT / "backend"


def _default_data_dir() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("SYSTEMDRIVE", "C:") + "\\") / "ClipForgeData"
    return Path.home() / "ClipForgeData"


class Settings(BaseSettings):
    """All settings, read from environment variables that start with CLIPFORGE_."""

    model_config = SettingsConfigDict(
        env_prefix="CLIPFORGE_",
        env_file=REPOSITORY_ROOT / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    # Files
    data_dir: Path = Field(default_factory=_default_data_dir)
    storage_quota_gb: int = Field(default=100, ge=1)
    min_free_disk_gb: int = Field(default=10, ge=1)
    max_upload_gb: int = Field(default=10, ge=1, le=100)

    # Pasted YouTube links. YouTube does not allow one app to download videos and
    # also upload through its API. So ClipForge only prepares posts for YouTube.
    youtube_links_enabled: bool = True

    # Speech. "auto" uses the graphics card and falls back to the processor.
    ai_device: Literal["auto", "cpu"] = "auto"
    # Which model writes which language. `.\\clipforge evaluate` compares them.
    english_model: Literal["turbo", "large", "small"] = "turbo"
    hindi_model: Literal["hindi", "large", "turbo"] = "hindi"
    hinglish_model: Literal["hinglish", "hinglish-large"] = "hinglish"
    # Only needed once, to download the model that separates speakers.
    huggingface_token: SecretStr = SecretStr("")

    # The language model that judges clips. It runs in Ollama, on this computer.
    ollama_url: str = "http://127.0.0.1:11434"
    language_model: str = "qwen3.5:4b"

    # Publishing. These values come from your own free apps at Meta and TikTok.
    meta_app_id: str = ""
    meta_app_secret: SecretStr = SecretStr("")
    # Only for apps with "Facebook Login for Business".
    meta_config_id: str = ""
    tiktok_client_key: str = ""
    tiktok_client_secret: SecretStr = SecretStr("")
    # Only after TikTok has checked your app. Before that, posts can be seen only by you.
    tiktok_audited: bool = False
    # How late a post may be before ClipForge asks you instead of sending it.
    post_grace_minutes: int = Field(default=15, ge=1, le=24 * 60)
    # Encrypts the sign-ins on a server without a Credential Manager. Leave it empty on Windows.
    token_key: SecretStr = SecretStr("")
    # Only for tests: a stand-in for the platforms on this computer.
    social_test_server: str = ""

    # Services
    database_url: str = ""
    redis_url: str = "redis://127.0.0.1:6379/0"

    # Network. The API is meant for this computer only.
    api_host: Literal["127.0.0.1", "localhost"] = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1024, le=65535)
    web_port: int = Field(default=5173, ge=1024, le=65535)

    # External programs. A bare name is looked up on PATH.
    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"
    nvidia_smi_path: str = "nvidia-smi"

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Jobs
    job_max_attempts: int = Field(default=3, ge=1, le=10)
    job_heartbeat_seconds: float = Field(default=1.0, gt=0)
    job_stale_after_seconds: float = Field(default=15.0, gt=0)
    job_retry_delay_seconds: float = Field(default=5.0, ge=0)

    @field_validator("data_dir")
    @classmethod
    def _data_dir_must_be_absolute(cls, value: Path) -> Path:
        value = value.expanduser()
        if not value.is_absolute():
            raise ValueError(
                "CLIPFORGE_DATA_DIR must be a full path, for example C:\\ClipForgeData"
            )
        return value

    @field_validator("ollama_url")
    @classmethod
    def _ollama_must_be_local(cls, value: str) -> str:
        address = urlsplit(value)
        if address.scheme != "http" or address.hostname not in ("127.0.0.1", "localhost"):
            raise ValueError(
                "CLIPFORGE_OLLAMA_URL must be on this computer, for example http://127.0.0.1:11434"
            )
        return value

    @field_validator("social_test_server")
    @classmethod
    def _test_server_must_be_local(cls, value: str) -> str:
        # Your sign-ins would go to this address, so it can never be another computer.
        address = urlsplit(value)
        if value and (address.scheme != "http" or address.hostname != "127.0.0.1"):
            raise ValueError("CLIPFORGE_SOCIAL_TEST_SERVER must begin with http://127.0.0.1")
        return value

    @field_validator("token_key")
    @classmethod
    def _key_must_fit(cls, value: SecretStr) -> SecretStr:
        if value.get_secret_value():
            try:
                Fernet(value.get_secret_value())
            except ValueError as error:
                raise ValueError("CLIPFORGE_TOKEN_KEY is not a valid key") from error
        return value

    @field_validator("language_model")
    @classmethod
    def _model_must_be_local(cls, value: str) -> str:
        if value.lower().endswith("cloud"):
            raise ValueError(
                "CLIPFORGE_LANGUAGE_MODEL is a cloud model. Your transcripts would leave this "
                "computer. Choose a local one, for example qwen3.5:4b"
            )
        return value

    @property
    def database_dir(self) -> Path:
        return self.data_dir / "db"

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def temp_dir(self) -> Path:
        return self.data_dir / "tmp"

    @property
    def model_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_gb * 1024**3

    @property
    def min_free_disk_bytes(self) -> int:
        return self.min_free_disk_gb * 1024**3

    @property
    def resolved_database_url(self) -> str:
        """The configured database, or SQLite inside the data folder."""
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.database_dir / 'clipforge.db').as_posix()}"

    @property
    def data_dir_is_synced(self) -> bool:
        """True when the data folder sits inside a cloud-synced folder."""
        parts = {part.lower() for part in self.data_dir.parts}
        return any(part.startswith(("onedrive", "dropbox", "google drive")) for part in parts)

    @property
    def allowed_origins(self) -> frozenset[str]:
        """Web addresses that may change data through the API."""
        ports = (self.web_port, self.api_port)
        return frozenset(f"http://{host}:{p}" for host in ("127.0.0.1", "localhost") for p in ports)

    def create_directories(self) -> None:
        """Create the data folders. Safe to call more than once."""
        for directory in (self.data_dir, self.database_dir, self.log_dir, self.temp_dir):
            directory.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    """Return the settings, read once per process."""
    return Settings()
