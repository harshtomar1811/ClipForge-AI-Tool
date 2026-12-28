"""Renders one clip, or one exact picture of it."""

import shutil
import time as clock
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from clipforge.core.processes import run_command
from clipforge.engines.edit.ass import write_ass
from clipforge.engines.edit.fonts import FOLDER as FONTS
from clipforge.engines.edit.timemap import TimeMap
from clipforge.engines.edit.types import EditPlan
from clipforge.engines.errors import EngineError
from clipforge.engines.media.encoders import (
    CPU_ENCODER,
    GPU_ENCODER,
    find_encoder_problem,
    gpu_encoding_works,
)
from clipforge.engines.media.tools import SAFE_INPUT, Tools, ffmpeg, ffprobe
from clipforge.engines.render import sound as sounds
from clipforge.engines.render.graph import (
    EARLY,
    Branch,
    describe_colours,
    find_branches,
    write_graph,
)
from clipforge.engines.render.types import Colours, Quality, Rendered, Size, SourceVideo

OnProgress = Callable[[float, str], None]

_FOR_JPEG = (
    "scale=in_color_matrix=bt709:in_range=tv:out_color_matrix=bt601:out_range=pc"
    ":flags=accurate_rnd+full_chroma_int,format=yuvj420p"
)

_CAPTIONS, _GRAPH, _FONTS = "captions.ass", "graph.txt", "fonts"
# The most data in one second, for each of the two sizes. Apps compress every video again,
# so more would only make the upload slower.
_MOST_MEGABITS = {1920: 16, 3840: 50}


def make_time_map(plan: EditPlan, source: SourceVideo) -> TimeMap:
    return TimeMap(plan, (cut for cut in plan.cuts if cut.is_on), source.rate)


def read_colours(tools: Tools, path: Path, stream: int, height: int) -> Colours:
    answer = ffprobe(
        tools,
        path,
        [
            *("-select_streams", str(stream), "-show_entries"),
            "stream=color_space,color_transfer,color_range",
        ],
        timeout=60,
    )
    return describe_colours((answer.get("streams") or [{}])[0], height)


def can_tone_map(tools: Tools) -> bool:
    result = run_command(tools.ffmpeg, ["-hide_banner", "-filters"], timeout=20)
    return " zscale " in result.stdout and " tonemap " in result.stdout


@dataclass
class Render:
    """One clip on its way to a file. `folder` is private and holds all unfinished files."""

    tools: Tools
    plan: EditPlan
    source: SourceVideo
    size: Size
    folder: Path
    notes: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.time = make_time_map(self.plan, self.source)
        if self.source.colours.hdr and not can_tone_map(self.tools):
            self.notes.append(
                "This HDR video needs a part that your FFmpeg does not have. The colours "
                "of the clip can look pale. Install the full build: winget install Gyan.FFmpeg"
            )
            colours = Colours(self.source.colours.matrix, self.source.colours.is_full_range)
            self.source = SourceVideo(
                self.source.path,
                self.source.width,
                self.source.height,
                self.source.rate,
                self.source.video_stream,
                self.source.audio_stream,
                colours,
            )

    # The complete clip

    def write(self, output: Path, quality: Quality, on_progress: OnProgress) -> Rendered:
        """Make the MP4 file. It appears at `output` only complete and checked."""
        started = clock.monotonic()
        on_progress(0.0, "Preparing the sound")
        sound, loudness = self._prepare_sound()
        on_progress(0.08, "Making the video")
        encoder = self._encode(
            output, sound, quality, lambda f: on_progress(0.08 + 0.9 * f, "Making the video")
        )
        on_progress(0.98, "Checking the file")
        pictures, duration_ms = self._check(output)
        return Rendered(
            pictures=pictures,
            duration_ms=duration_ms,
            size_bytes=output.stat().st_size,
            encoder=encoder,
            seconds=round(clock.monotonic() - started, 1),
            loudness_before=loudness.before,
            loudness_after=loudness.after,
            notes=tuple(self.notes),
        )

    def _prepare_sound(self) -> tuple[Path, sounds.Loudness]:
        pieces = self.time.pieces
        margin = 200.0  # Cuts reach a little over their borders.
        begin = max(0.0, self.time.time_of(pieces[0].first) - margin)
        end = self.time.time_of(pieces[-1].end) + margin
        source = self.source
        original = sounds.read_sound(
            self.tools, source.path, source.audio_stream, begin, end - begin, self.folder
        )
        finished = sounds.cut_sound(original, self.time, begin)
        loudness = sounds.Loudness(None, None, 0.0)
        if self.plan.loudness is not None:
            finished, loudness = sounds.even_out(
                self.tools, finished, self.plan.loudness, self.folder
            )
        path = self.folder / "sound.f32"
        finished.astype("<f4").tofile(path)
        return path, loudness

    def _encode(
        self, output: Path, sound: Path, quality: Quality, on_progress: Callable[[float], None]
    ) -> str:
        branches = find_branches(self.plan, self.time)
        video = self._video_arguments(branches)

        def run(encoder: str) -> str:
            ffmpeg(
                self.tools,
                [
                    *(*video, *sounds.RAW, "-i", sound.name),
                    *("-map", "[out]", "-map", "1:a"),
                    *self._encoder_options(encoder, quality),
                    *("-c:a", "aac", "-b:a", "192k"),
                    # No name of a program and no other traces of the original.
                    *("-map_metadata", "-1", "-map_chapters", "-1"),
                    *("-movflags", "+faststart", "-f", "mp4", str(output)),
                ],
                folder=self.folder,
                duration_ms=round(self.time.length_ms),
                on_progress=on_progress,
            )
            return encoder

        if quality == Quality.BEST:
            return run(CPU_ENCODER)
        if not gpu_encoding_works(self.tools):
            problem = find_encoder_problem(self.tools, GPU_ENCODER)
            self.notes.append(f"The graphics card cannot make videos now: {problem}.")
            return run(CPU_ENCODER)
        try:
            return run(GPU_ENCODER)
        except EngineError as error:
            if error.code != "ffmpeg_failed":
                raise
            self.notes.append(
                "The graphics card stopped in the middle, so the processor made this video."
            )
            return run(CPU_ENCODER)

    def _video_arguments(self, branches: Sequence[Branch]) -> list[str]:
        """The input and the filter graph. Also writes the files that the graph reads."""
        captions = write_ass(self.plan, self.time)
        if captions:
            (self.folder / _CAPTIONS).write_text(captions, encoding="utf-8")
            (self.folder / _FONTS).mkdir(exist_ok=True)
            for font in FONTS.glob("*.ttf"):
                shutil.copyfile(font, self.folder / _FONTS / font.name)
        graph = write_graph(
            self.plan,
            self.time,
            self.source,
            self.size,
            captions=_CAPTIONS if captions else None,
            fonts=_FONTS,
            branches=branches,
        )
        # In a file, because Windows allows only 32,767 letters in one command.
        (self.folder / _GRAPH).write_text(graph, encoding="utf-8")
        rate = self.time.rate
        first, last = branches[0].first, branches[-1].first + branches[-1].count
        begin = max(0.0, float((first - EARLY) / rate))
        length = float((last - first + 2) / rate)
        return [
            *(*SAFE_INPUT, "-ss", f"{begin:.6f}", "-t", f"{length:.6f}"),
            *("-i", str(self.source.path)),
            *(graph_option(self.tools), _GRAPH),
        ]

    def _encoder_options(self, encoder: str, quality: Quality) -> list[str]:
        most = _MOST_MEGABITS.get(self.size.height, 16)
        limits = ["-maxrate", f"{most}M", "-bufsize", f"{2 * most}M"]
        # A picture that stands alone every two seconds, as the apps recommend.
        every = str(max(1, round(2 * float(self.time.rate))))
        shared = [
            *("-profile:v", "high", "-pix_fmt", "yuv420p", "-g", every, *limits),
            *("-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"),
            *("-color_range", "tv", "-video_track_timescale", _timescale(self.time)),
        ]
        if encoder == GPU_ENCODER:
            return [
                *("-c:v", GPU_ENCODER, "-preset", "p5", "-tune", "hq", "-rc", "vbr"),
                *("-cq", "21", "-b:v", "0", "-spatial-aq", "1", "-bf", "2", *shared),
            ]
        preset = "slow" if quality == Quality.BEST else "fast"
        return ["-c:v", CPU_ENCODER, "-preset", preset, "-crf", "18", *shared]

    def _check(self, output: Path) -> tuple[int, int]:
        """Read the finished file again. A wrong clip must never look like a good one."""
        answer = ffprobe(
            self.tools,
            output,
            ["-show_streams", "-show_format", "-count_packets"],
            timeout=120,
        )
        streams = {s.get("codec_type"): s for s in answer.get("streams", [])}
        video, sound = streams.get("video"), streams.get("audio")
        if video is None or sound is None:
            raise EngineError("bad_output", "The finished video has no picture or no sound.")
        pictures = int(video.get("nb_read_packets", 0))
        duration_ms = round(float(answer["format"]["duration"]) * 1000)
        one = 1000 / float(self.time.rate)
        problems = []
        if (int(video["width"]), int(video["height"])) != (self.size.width, self.size.height):
            problems.append(f"its size is {video['width']} x {video['height']}")
        if pictures != self.time.pictures:
            problems.append(f"it has {pictures} pictures and not {self.time.pictures}")
        if abs(duration_ms - self.time.length_ms) > one:
            problems.append(f"it lasts {duration_ms} ms and not {self.time.length_ms:.0f} ms")
        if problems:
            raise EngineError(
                "bad_output", f"The finished video is not right: {', '.join(problems)}."
            )
        return pictures, duration_ms

    # One picture

    def write_picture(self, output: Path, at_ms: float) -> float:
        """Draw the picture that the finished clip shows at this time. Returns its time."""
        picture = min(self.time.pictures - 1, max(0, int(at_ms * float(self.time.rate) / 1000)))
        piece = next(p for p in self.time.pieces if picture < p.place + p.count)
        number = piece.first + picture - piece.place
        whole = next(
            b for b in find_branches(self.plan, self.time) if b.first <= number < b.first + b.count
        )
        arguments = self._video_arguments([Branch(whole.part, number, 1)])
        path = self.folder / _GRAPH
        # The captions must believe that it is already this late.
        graph = path.read_text(encoding="utf-8").replace("setpts=N", f"setpts=N+{picture}")
        # JPEG files store colours in another way than HD videos.
        graph = graph.replace("[out]", f",{_FOR_JPEG}[out]")
        path.write_text(graph, encoding="utf-8")
        ffmpeg(
            self.tools,
            [
                *(*arguments, "-map", "[out]", "-frames:v", "1"),
                *("-c:v", "mjpeg", "-pix_fmt", "yuvj420p", "-q:v", "2"),
                *("-f", "image2", "-update", "1", str(output)),
            ],
            folder=self.folder,
        )
        return float(picture * 1000 / self.time.rate)


def _timescale(time: TimeMap) -> str:
    """So fine that every picture begins at a whole number."""
    return str(time.rate.numerator * (1 if time.rate.numerator > 10_000 else 1000))


@lru_cache
def _options_of(program: str) -> str:
    return run_command(program, ["-hide_banner", "-h", "long"], timeout=20).stdout


def graph_option(tools: Tools) -> str:
    """Newer versions of FFmpeg read any option from a file, and will drop the old way."""
    old = "-filter_complex_script"
    return old if old in _options_of(tools.ffmpeg) else "-/filter_complex"
