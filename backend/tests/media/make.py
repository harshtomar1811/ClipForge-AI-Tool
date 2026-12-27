"""Makes test videos with FFmpeg. Their length, size and content are known exactly.

The picture is a moving test pattern. At the start of every second, a white square
flashes in the corner and a beep sounds, both for 0.1 seconds. Tests can therefore
measure whether sound and picture stay together.
"""

import array
import itertools
import subprocess
from pathlib import Path

PICTURE = (
    "testsrc2=size={size}:rate={rate}:duration={seconds},"
    "drawbox=x=0:y=0:w=iw/4:h=ih/4:color=white:t=fill:enable='lt(mod(t+0.001,1),0.1)'"
)
BEEPS = (
    "sine=frequency=1000:duration={seconds}:sample_rate=48000,volume='lt(mod(t,1),0.1)':eval=frame"
)

CODECS = {
    ".mp4": ["-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac"],
    ".mov": ["-c:v", "libx264", "-preset", "ultrafast", "-c:a", "pcm_s16le"],
    ".mkv": ["-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac"],
    ".avi": ["-c:v", "mpeg4", "-q:v", "5", "-c:a", "mp3"],
    ".webm": ["-c:v", "libvpx", "-deadline", "realtime", "-cpu-used", "8", "-c:a", "libopus"],
    ".ts": ["-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac"],
}


def ffmpeg(*arguments: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *arguments], check=True)


def make_video(
    path: Path,
    *,
    seconds: float = 4,
    size: str = "640x360",
    rate: str = "30",
    options: tuple[str, ...] = (),
) -> Path:
    ffmpeg(
        *("-f", "lavfi", "-i", PICTURE.format(size=size, rate=rate, seconds=seconds)),
        *("-f", "lavfi", "-i", BEEPS.format(seconds=seconds)),
        *("-pix_fmt", "yuv420p", *CODECS[path.suffix], *options, str(path)),
    )
    return path


def make_video_with_sound(path: Path, sound: Path) -> Path:
    """A plain picture with the given sound."""
    ffmpeg(
        *("-f", "lavfi", "-i", "color=navy:size=320x180:rate=25", "-i", str(sound), "-shortest"),
        *("-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac"),
        str(path),
    )
    return path


def make_silent_video(path: Path) -> Path:
    picture = PICTURE.format(size="320x180", rate="30", seconds=2)
    ffmpeg("-f", "lavfi", "-i", picture, "-pix_fmt", "yuv420p", *CODECS[path.suffix][:4], str(path))
    return path


def make_sound_only(path: Path) -> Path:
    ffmpeg("-f", "lavfi", "-i", BEEPS.format(seconds=2), "-c:a", "aac", str(path))
    return path


def make_uneven_video(path: Path, *, seconds: float = 6) -> Path:
    """Like a phone or screen recording: many frames are missing at random places."""
    ffmpeg(
        *("-f", "lavfi", "-i", PICTURE.format(size="640x360", rate="30", seconds=seconds)),
        *("-f", "lavfi", "-i", BEEPS.format(seconds=seconds)),
        *("-vf", "select='not(eq(mod(n,7),3)+eq(mod(n,11),5))'", "-fps_mode", "vfr"),
        *("-pix_fmt", "yuv420p", *CODECS[path.suffix], str(path)),
    )
    return path


def find_flashes(path: Path, rate: int) -> list[float]:
    """The times, in seconds, at which the white square appears."""
    size = 16
    arguments = ["-i", str(path), "-vf", f"fps={rate},crop=iw/5:ih/5:0:0,scale={size}:{size}"]
    pixels = _decode(*arguments, "-pix_fmt", "gray", "-f", "rawvideo")
    frames = [pixels[i : i + size * size] for i in range(0, len(pixels), size * size)]
    return _rises([min(frame) > 200 for frame in frames], rate)


def find_beeps(path: Path) -> list[float]:
    """The times, in seconds, at which a beep starts."""
    data = _decode("-i", str(path), "-ac", "1", "-ar", "8000", "-f", "s16le")
    samples = array.array("h", data)
    window = 80  # 10 milliseconds
    loud = [max(samples[i : i + window]) > 500 for i in range(0, len(samples), window)]
    return _rises(loud, 100)


def _decode(*arguments: str) -> bytes:
    command = ["ffmpeg", "-v", "error", *arguments, "-"]
    return subprocess.run(command, check=True, capture_output=True).stdout


def _rises(states: list[bool], rate: int) -> list[float]:
    pairs = itertools.pairwise([False, *states])
    return [index / rate for index, (before, now) in enumerate(pairs) if now and not before]


def cut_file(source: Path, path: Path, *, keep: float) -> Path:
    """The first part of a file, like an interrupted copy."""
    data = source.read_bytes()
    path.write_bytes(data[: int(len(data) * keep)])
    return path
