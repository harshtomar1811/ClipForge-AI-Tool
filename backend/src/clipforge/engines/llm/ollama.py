"""Talks to Ollama, the program that runs language models on this computer.

Ollama is a separate program with its own small web server. ClipForge sends it a
text and gets a text back. It never sends anything to another computer: the
address must be this one, and Ollama's cloud models are refused.
"""

import http.client
import json
import logging
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from clipforge.engines.errors import EngineError

logger = logging.getLogger(__name__)

# Older versions ignored the answer format of Qwen 3.5 when "thinking" was off.
OLDEST_VERSION = (0, 31, 2)

# How much text the model can hold at once, counted in pieces of words. The longest
# clip in Hindi, the instructions and the answer together need about half of it.
CONTEXT_LENGTH = 8192

# If ClipForge is stopped in the middle, Ollama frees the graphics memory by itself.
KEEP_LOADED = "1m"

ANSWER_TIMEOUT_SECONDS = 300
QUICK_TIMEOUT_SECONDS = 3

INSTALL_HINT = "Install Ollama with: winget install --exact --id Ollama.Ollama"


@dataclass(frozen=True, slots=True)
class ModelState:
    """Can the language model be used right now? If not, why, and what helps."""

    model: str
    version: str = ""
    digest: str = ""
    problem: str = ""
    fix: str = ""
    # Something to improve, although the model can be used.
    warning: str = ""

    @property
    def is_ready(self) -> bool:
        return not self.problem

    @property
    def title(self) -> str:
        """The name and exact version, saved with every search."""
        return f"{self.model} ({self.digest[:7]})" if self.digest else self.model


@dataclass(frozen=True, slots=True)
class MemoryUse:
    total_bytes: int
    graphics_bytes: int

    @property
    def device(self) -> str:
        if self.graphics_bytes <= 0:
            return "Processor"
        if self.graphics_bytes < self.total_bytes * 0.98:
            return "Graphics card and processor"
        return "Graphics card"


class Ollama:
    def __init__(self, url: str, model: str, *, only_cpu: bool = False) -> None:
        address = urlsplit(url)
        self._host = address.hostname or "127.0.0.1"
        self._port = address.port or 11434
        self.model = model
        self._only_cpu = only_cpu

    def look(self) -> ModelState:
        """Check everything that could be missing. Never raises an error."""
        try:
            version = str(self._ask("GET", "/api/version").get("version", ""))
            models = {entry["name"]: entry for entry in self._ask("GET", "/api/tags")["models"]}
        except (EngineError, KeyError, TypeError):
            return ModelState(
                self.model,
                problem="Ollama is not running.",
                fix=f"Open Ollama from the Start menu. {INSTALL_HINT}",
            )
        entry = models.get(self.model) or models.get(f"{self.model}:latest")
        if entry is None:
            return ModelState(
                self.model,
                version=version,
                problem=f"The language model {self.model} is not installed.",
                fix="Run: .\\clipforge models language",
            )
        if entry.get("remote_host") or entry.get("remote_model"):
            return ModelState(
                self.model,
                version=version,
                problem=f"{self.model} runs in the cloud, not on this computer.",
                fix="Choose a local model in .env, for example CLIPFORGE_LANGUAGE_MODEL=qwen3.5:4b",
            )
        warning = ""
        if _read_version(version) < OLDEST_VERSION:
            needed = ".".join(map(str, OLDEST_VERSION))
            warning = (
                f"Ollama {version} is older than {needed}, and may ignore the answer format. "
                "Update it: winget upgrade --exact --id Ollama.Ollama"
            )
        return ModelState(
            self.model, version=version, digest=str(entry.get("digest", "")), warning=warning
        )

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        shape: dict[str, Any],
        longest_answer: int,
    ) -> str:
        """Ask the model. `shape` is the JSON schema that the answer must have."""
        options: dict[str, Any] = {
            # Always the most likely word, so the same clip gets the same answer.
            "temperature": 0,
            "seed": 1,
            # The model's own default would punish words that appear twice, and a quote
            # must repeat words.
            "presence_penalty": 0,
            "num_ctx": CONTEXT_LENGTH,
            "num_predict": longest_answer,
        }
        if self._only_cpu:
            options["num_gpu"] = 0
        answer = self._ask(
            "POST",
            "/api/chat",
            {
                "model": self.model,
                "messages": messages,
                "format": shape,
                # Qwen can write a long text for itself before it answers. With 200
                # questions for an hour of video, that would take far too long.
                "think": False,
                "stream": False,
                "keep_alive": KEEP_LOADED,
                "options": options,
            },
            timeout=ANSWER_TIMEOUT_SECONDS,
        )
        return str(answer.get("message", {}).get("content", ""))

    def memory_use(self) -> MemoryUse | None:
        """How much memory the loaded model needs. None if it is not loaded."""
        for entry in self._ask("GET", "/api/ps").get("models") or []:
            if entry.get("name") in (self.model, f"{self.model}:latest"):
                return MemoryUse(int(entry.get("size", 0)), int(entry.get("size_vram", 0)))
        return None

    def unload(self) -> None:
        """Free the graphics memory for the next step. Not worth an error if it fails."""
        try:
            self._ask(
                "POST",
                "/api/chat",
                {"model": self.model, "messages": [], "keep_alive": 0, "stream": False},
                timeout=30,
            )
        except EngineError:
            logger.warning("The language model could not be unloaded", exc_info=True)

    def pull(self, on_progress: Callable[[str, float], None]) -> None:
        """Download the model. A stopped download continues where it stopped."""
        for line in self._stream("/api/pull", {"model": self.model}):
            if message := line.get("error"):
                raise EngineError(
                    "download_failed", f"The download stopped: {message}", retryable=True
                )
            total = int(line.get("total") or 0)
            on_progress(
                str(line.get("status", "")), int(line.get("completed") or 0) / total if total else 0
            )

    def _ask(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        timeout: float = QUICK_TIMEOUT_SECONDS,
    ) -> dict[str, Any]:
        connection = http.client.HTTPConnection(self._host, self._port, timeout=timeout)
        try:
            response = self._send(connection, method, path, body)
            answer = json.loads(response.read() or b"{}")
        except (OSError, http.client.HTTPException, ValueError) as error:
            raise _unreachable(error) from error
        finally:
            connection.close()
        if response.status != 200:
            message = answer.get("error") if isinstance(answer, dict) else None
            raise EngineError(
                "ollama_failed", f"Ollama reported a problem: {message or response.status}"
            )
        return answer if isinstance(answer, dict) else {}

    def _stream(self, path: str, body: dict[str, Any]) -> Iterator[dict[str, Any]]:
        connection = http.client.HTTPConnection(self._host, self._port, timeout=120)
        try:
            response = self._send(connection, "POST", path, body)
            for line in response:
                if line.strip():
                    yield json.loads(line)
        except (OSError, http.client.HTTPException, ValueError) as error:
            raise _unreachable(error) from error
        finally:
            connection.close()

    @staticmethod
    def _send(
        connection: http.client.HTTPConnection, method: str, path: str, body: dict[str, Any] | None
    ) -> http.client.HTTPResponse:
        data = None if body is None else json.dumps(body).encode()
        connection.request(method, path, data, {"Content-Type": "application/json"})
        return connection.getresponse()


def _unreachable(error: Exception) -> EngineError:
    if isinstance(error, TimeoutError):
        return EngineError("ollama_timeout", "Ollama did not answer in time.", retryable=True)
    return EngineError("ollama_unreachable", "Ollama is not running.", retryable=True)


def _read_version(text: str) -> tuple[int, ...]:
    """ "0.31.2-rc1" becomes (0, 31, 2)."""
    return tuple(int(part) for part in re.findall(r"\d+", text.split("-")[0])[:3])
