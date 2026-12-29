"""Takes single pictures out of a video, small and quickly, for lists of clips."""

import tempfile
import threading
from collections.abc import Sequence
from pathlib import Path

from clipforge.engines.errors import EngineError
from clipforge.engines.media.tools import SAFE_INPUT, Tools, ffmpeg

# Loading a list asks for many pictures at once. The computer should stay usable.
_AT_ONCE = threading.BoundedSemaphore(3)

# x, y, width and height, as parts of the picture.
Area = tuple[float, float, float, float]


def take_picture(
    tools: Tools, video: Path, time_ms: float, *, width: int, areas: Sequence[Area] = ()
) -> bytes:
    """A JPEG file. With areas, only these are shown, one below the other."""
    if areas:
        names = [f"[a{i}]" for i in range(len(areas))]
        height = round(width * 16 / 9 / len(areas) / 2) * 2
        lines = [f"[0:v:0]split={len(areas)}{''.join(names)}"]
        lines += [
            f"{name}crop=iw*{w:.5f}:ih*{h:.5f}:iw*{x:.5f}:ih*{y:.5f},scale={width}:{height}[b{i}]"
            for i, (name, (x, y, w, h)) in enumerate(zip(names, areas, strict=True))
        ]
        stack = "".join(f"[b{i}]" for i in range(len(areas)))
        joined = f"vstack=inputs={len(areas)}" if len(areas) > 1 else "null"
        lines.append(f"{stack}{joined},setsar=1[out]")
        graph = ";".join(lines)
    else:
        graph = f"[0:v:0]scale={width}:-2,setsar=1[out]"
    with (
        _AT_ONCE,
        tempfile.TemporaryDirectory(prefix="clipforge-", ignore_cleanup_errors=True) as folder,
    ):
        output = Path(folder) / "picture.jpg"
        ffmpeg(
            tools,
            [
                *(*SAFE_INPUT, "-ss", f"{max(0.0, time_ms) / 1000:.3f}", "-i", str(video)),
                *("-filter_complex", graph, "-map", "[out]", "-frames:v", "1"),
                *("-c:v", "mjpeg", "-pix_fmt", "yuvj420p", "-q:v", "5"),
                *("-f", "image2", "-update", "1", str(output)),
            ],
        )
        if not output.is_file():
            raise EngineError("no_picture", "The video has no picture at this moment.")
        return output.read_bytes()
