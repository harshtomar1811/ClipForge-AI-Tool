"""A small stand-in for Ollama, with the same addresses and the same shapes.

It is no language model. It answers with a rule, so that tests know what must come
out. `behave` replaces the rule, to give broken answers or none at all.
"""

import json
import re
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

Behaviour = Callable[[str, str], str]

RATED = ("hook", "completeness", "information", "standalone", "emotion", "ending")


def read_clip(material: str) -> str:
    """The transcript inside a question, without the names of the speakers."""
    clip = material.split("<clip>\n", 1)[1].split("\n</clip>", 1)[0]
    return re.sub(r"(?m)^[A-Z?]: ", "", clip).replace("\n", " ")


def sensible(rules: str, material: str) -> str:
    """Rates by the number of digits in the clip, and quotes its first and last words."""
    if "write headlines" in rules:
        words = read_clip(material).split()
        first, last = " ".join(words[:5]), " ".join(words[-5:])
        return json.dumps({"question": first, "claim": last, "description": " ".join(words[5:11])})
    if "what the video is about" in rules:
        return json.dumps({"summary": "Two people talk."})
    words = read_clip(material).split()
    rating = min(5, 1 + sum(any(c.isdigit() for c in word) for word in words))
    answer: dict[str, Any] = {
        name: {"quote": " ".join(words[:4]), "rating": rating} for name in RATED
    }
    answer["ending"]["quote"] = " ".join(words[-4:])
    return json.dumps(answer | {"reason": "It has a clear point."})


class FakeOllama:
    def __init__(self) -> None:
        self.version = "0.32.0"
        self.models: list[dict[str, Any]] = [
            {"name": "qwen3.5:4b", "digest": "7f3251fa6878", "size": 3_300_000_000}
        ]
        self.behave: Behaviour = sensible
        # Everything that was asked, in order.
        self.questions: list[dict[str, Any]] = []
        self.is_loaded = False
        self.misses_the_card = False
        self.port = 0

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def answer(self, method: str, path: str, body: dict[str, Any]) -> tuple[int, Any]:
        match method, path:
            case "GET", "/api/version":
                return 200, {"version": self.version}
            case "GET", "/api/tags":
                return 200, {"models": self.models}
            case "GET", "/api/ps":
                size = 4_600_000_000
                on_card = 0 if self.misses_the_card else size
                loaded = {"name": "qwen3.5:4b", "size": size, "size_vram": on_card}
                return 200, {"models": [loaded] if self.is_loaded else []}
            case "POST", "/api/chat":
                if body["model"] not in {model["name"] for model in self.models}:
                    return 404, {"error": f"model '{body['model']}' not found"}
                if not body["messages"]:
                    self.is_loaded = body.get("keep_alive") != 0
                    return 200, {"done": True, "done_reason": "unload"}
                self.is_loaded = True
                self.questions.append(body)
                rules, *_, question = (message["content"] for message in body["messages"])
                content = self.behave(rules, question)
                return 200, {"message": {"role": "assistant", "content": content}, "done": True}
            case "POST", "/api/pull":
                self.models.append({"name": body["model"], "digest": "abcdef123456"})
                return 200, [
                    {"status": "pulling manifest"},
                    {"status": "pulling abcdef", "total": 100, "completed": 50},
                    {"status": "success"},
                ]
        return 404, {"error": "not found"}


@contextmanager
def run_fake_ollama() -> Iterator[FakeOllama]:
    fake = FakeOllama()

    class Handler(BaseHTTPRequestHandler):
        def _reply(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
            try:
                status, answer = fake.answer(self.command, self.path, body)
            except ConnectionAbortedError:
                self.close_connection = True  # As if Ollama had crashed.
                return
            lines = answer if isinstance(answer, list) else [answer]
            data = "\n".join(json.dumps(line) for line in lines).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = _reply

        def log_message(self, *_: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    fake.port = server.server_port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield fake
    finally:
        server.shutdown()
        server.server_close()
