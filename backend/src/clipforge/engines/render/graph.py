"""Writes the filter graph: the instructions for FFmpeg about every picture.

A graph is a text. Pictures come in on the left, every filter changes them, and a name in
brackets says where they go next:

    [0:0] fps -> split -> [s0] cut, crop, scale -> [v0] \\
                       -> [s1] cut, crop, scale -> [v1]  -> concat -> captions -> [out]

Each branch makes one piece of the finished clip: neighbouring pictures with one layout.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise

from clipforge.engines.edit.timemap import TimeMap
from clipforge.engines.edit.types import EditPlan, Zoom
from clipforge.engines.render.types import Colours, Size, SourceVideo
from clipforge.engines.vision.types import Layout, Part, Window

# FFmpeg jumps to this moment before the first picture. A quarter of a picture early,
# rounding can never lose the first picture, nor catch the one before.
EARLY = Fraction(1, 4)

_SCALER = "lanczos+accurate_rnd+full_chroma_int"
# Zooms come closer to the eyes, which are a third of the way down.
_ZOOM_X, _ZOOM_Y = 0.5, 0.36
_BACK_SECONDS = 1.0
_DARKER = 0.55

# Brings the brightness of an HDR video to what every phone can show.
_TONE_MAP = (
    "zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,"
    "tonemap=tonemap=mobius:desat=0,zscale=t=bt709:m=bt709:r=tv"
)


@dataclass(frozen=True, slots=True)
class Branch:
    """Pictures `first` to `first + count` of the original, all with the same layout."""

    part: Part
    first: int
    count: int


def find_branches(plan: EditPlan, time: TimeMap) -> list[Branch]:
    """Every kept piece, divided where the layout changes."""
    branches = []
    for piece in time.pieces:
        first = piece.first
        while first < piece.end:
            part = plan.part_at(time.time_of(first))
            last = first + 1
            while last < piece.end and time.time_of(last) + 0.999 < part.end_ms:
                last += 1
            if part is plan.parts[-1]:
                last = piece.end
            branches.append(Branch(part, first, last - first))
            first = last
    return branches


def write_graph(
    plan: EditPlan,
    time: TimeMap,
    source: SourceVideo,
    size: Size,
    *,
    captions: str | None,
    fonts: str,
    branches: Sequence[Branch] | None = None,
) -> str:
    """The graph for the whole clip, or only for some branches.

    `captions` is the name of the ASS file, and `fonts` the folder with its fonts. Both
    are relative: a colon as in C:\\ has a meaning of its own inside a graph.
    """
    branches = find_branches(plan, time) if branches is None else branches
    begin = branches[0].first
    names = [f"[s{i}]" for i in range(len(branches))]
    start = f"[0:{source.video_stream}]fps={time.rate}:start_time=0,"
    # A video can end a little earlier than its sound. Then its last picture stays.
    start += "tpad=stop_mode=clone:stop_duration=2,setsar=1"
    lines = [
        start + (f",split={len(names)}{''.join(names)}" if len(names) > 1 else names[0]),
    ]
    for index, branch in enumerate(branches):
        a = branch.first - begin
        cut = f"trim=start_frame={a}:end_frame={a + branch.count},setpts=PTS-STARTPTS"
        # A zoom ends where its layout ends, because there the picture jumps anyway.
        part = branch.part
        zooms = [z for z in plan.zooms if part.start_ms <= z.start_ms < part.end_ms]
        lines += _Layouts(source, size, time, branch, zooms).write(f"[s{index}]{cut}", index)
    finished = [f"[v{i}]" for i in range(len(branches))]
    if len(branches) > 1:
        lines.append(f"{''.join(finished)}concat=n={len(branches)}:v=1:a=0[joined]")
        last = "[joined]"
    else:
        last = finished[0]
    # Count the pictures again, so that every one lasts exactly equally long.
    end = [f"settb={1 / time.rate}", "setpts=N"]
    if source.colours.hdr:
        end.append(_TONE_MAP)
    end.append("format=yuv420p")
    if captions:
        end.append(f"ass=filename={captions}:fontsdir={fonts}")
    lines.append(f"{last}{','.join(end)}[out]")
    return ";\n".join(lines)


@dataclass(frozen=True, slots=True)
class _Layouts:
    source: SourceVideo
    size: Size
    time: TimeMap
    branch: Branch
    zooms: Sequence[Zoom]

    def write(self, start: str, index: int) -> list[str]:
        part = self.branch.part
        out = f"[v{index}]"
        if part.layout == Layout.FIT or not part.windows:
            return self._fit(start, index, out)
        if len(part.windows) == 1:
            return [f"{start},{self._window(part.windows[0], self.size)}{out}"]
        half = Size(self.size.width, self.size.height // len(part.windows))
        names = [f"[w{index}_{i}]" for i in range(len(part.windows))]
        cuts = [f"[c{index}_{i}]" for i in range(len(part.windows))]
        lines = [f"{start},split={len(names)}{''.join(names)}"]
        for name, cut, window in zip(names, cuts, part.windows, strict=True):
            lines.append(f"{name}{self._window(window, half)}{cut}")
        lines.append(f"{''.join(cuts)}vstack=inputs={len(cuts)},setsar=1{out}")
        return lines

    def _scale(self, width: str, height: str, *, flags: str = _SCALER, more: str = "") -> str:
        colours = self.source.colours
        # HDR keeps its own colours until the end, where all of them are converted.
        target = "bt709" if colours.hdr is None else colours.matrix
        known = f"in_color_matrix={colours.matrix}:out_color_matrix={target}"
        area = f"in_range={'pc' if colours.is_full_range else 'tv'}:out_range=tv"
        return f"scale=w={width}:h={height}:flags={flags}:{known}:{area}{more}"

    @property
    def _pixels(self) -> str:
        """How colours are stored on the way. HDR needs finer steps."""
        return f"format={'yuv420p' if self.source.colours.hdr is None else 'yuv420p10le'}"

    def _window(self, window: Window, size: Size) -> str:
        """Cut one window out and enlarge it.

        A crop can only move by whole pixels. In the small original, slow movements would
        tremble. So the crop is done twice: first a fixed area that the window never
        leaves, then, after enlarging it, the window itself. One pixel of the large
        picture is too little to see.
        """
        source = self.source
        width, height = window.width * source.width, window.height * source.height
        across, down = size.width / width, size.height / height
        points = self._points(window)
        left, right = _even_span([p[1] * source.width for p in points], width, source.width)
        top, bottom = _even_span([p[2] * source.height for p in points], height, source.height)

        filters = []
        if (right - left, bottom - top) != (source.width, source.height):
            filters.append(f"crop={right - left}:{bottom - top}:{left}:{top}:exact=1")
        big_width = max(size.width, round((right - left) * across))
        big_height = max(size.height, round((bottom - top) * down))
        # Where the window is inside of the large picture, for each picture number n.
        x = _broken_line([(n, (px * source.width - left) * across) for n, px, _ in points])
        y = _broken_line([(n, (py * source.height - top) * down) for n, _, py in points])
        zoom = self._zoom()
        if zoom is None:
            filters.append(self._scale(str(big_width), str(big_height)))
        else:
            wide, high = f"'round({big_width}*({zoom}))'", f"'round({big_height}*({zoom}))'"
            filters.append(self._scale(wide, high, more=":eval=frame"))
            x = f"({x})*({zoom})+{size.width * _ZOOM_X:.3f}*({zoom}-1)"
            y = f"({y})*({zoom})+{size.height * _ZOOM_Y:.3f}*({zoom}-1)"
        if zoom is not None or (big_width, big_height) != (size.width, size.height):
            filters.append(f"crop={size.width}:{size.height}:x='round({x})':y='round({y})':exact=1")
        # While zooming, the size of the pictures changes all the time. The crop only notices
        # that if it directly follows the scaler, so the format comes last.
        return ",".join([*filters, self._pixels, "setsar=1"])

    def _points(self, window: Window) -> list[tuple[float, float, float]]:
        """The way of the window: picture number inside of this branch, left, top."""
        begin = self.time.time_of(self.branch.first)
        end = self.time.time_of(self.branch.first + self.branch.count - 1)
        times = [begin, *(p.time_ms for p in window.points if begin < p.time_ms < end), end]
        rate = float(self.time.rate) / 1000
        return [((t - begin) * rate, *window.at(t)) for t in sorted(set(times))]

    def _zoom(self) -> str | None:
        """How much closer the picture is, as a formula. 1 is the normal size."""
        rate = float(self.time.rate) / 1000
        begin = self.time.time_of(self.branch.first)
        end = begin + self.branch.count / rate
        terms = []
        for zoom in self.zooms:
            if zoom.until_ms + _BACK_SECONDS * 1000 <= begin or zoom.start_ms >= end:
                continue
            up = _ease((zoom.start_ms - begin) * rate, (zoom.end_ms - zoom.start_ms) * rate)
            back = _ease((zoom.until_ms - begin) * rate, _BACK_SECONDS * 1000 * rate)
            terms.append(f"{zoom.factor - 1:.4f}*({up}-{back})")
        return "+".join(["1", *terms]) if terms else None

    def _fit(self, start: str, index: int, out: str) -> list[str]:
        """The whole picture, over a large, blurred and darker copy of itself."""
        source, size = self.source, self.size
        factor = min(size.width / source.width, size.height / source.height)
        width = min(size.width, round(source.width * factor / 2) * 2)
        height = min(size.height, round(source.height * factor / 2) * 2)
        reach = min(source.width, round(source.height * size.width / size.height / 2) * 2)
        middle = (source.width - reach) // 2
        # Blurring a tiny copy looks the same and is a hundred times faster.
        tiny = self._scale("72", "128", flags="area")
        dark = f"lutyuv=y='minval+(val-minval)*{_DARKER}'"
        for plane in "uv":
            dark += f":{plane}='(minval+maxval)/2+(val-(minval+maxval)/2)*{_DARKER}'"
        large = f"scale=w={size.width}:h={size.height}:flags=bicubic"
        kind = "yuv420" if source.colours.hdr is None else "yuv420p10"
        place = f"x={(size.width - width) // 2}:y={(size.height - height) // 2}"
        return [
            f"{start},split=2[b{index}][f{index}]",
            f"[b{index}]crop={reach}:{source.height}:{middle}:0,{tiny},{self._pixels},gblur=sigma=8:steps=3,"
            f"{dark},{large}[d{index}]",
            f"[f{index}]{self._scale(str(width), str(height))},{self._pixels}[g{index}]",
            f"[d{index}][g{index}]overlay={place}:format={kind},setsar=1{out}",
        ]


def _even_span(starts: Sequence[float], length: float, limit: int) -> tuple[int, int]:
    """The smallest area with even borders that holds every place of the window."""
    first = max(0, int(min(starts) / 2 + 1e-6) * 2)
    last = -(-(max(starts) + length - 1e-3) // 2) * 2
    return first, min(limit - limit % 2, max(first + 2, int(last)))


def _broken_line(points: Sequence[tuple[float, float]]) -> str:
    """A formula in n that goes through all points in straight lines.

    It adds up the steps between the points, one after the other. Conditions inside of
    conditions would be shorter for two points, but FFmpeg refuses a hundred of them.
    """
    terms = [f"{points[0][1]:.3f}"]
    for (start, a), (end, b) in pairwise(points):
        if abs(b - a) >= 0.001 and end > start:
            terms.append(f"{b - a:+.3f}*clip((n-{start:.3f})/{end - start:.3f},0,1)")
    return "".join(terms)


def _ease(start: float, length: float) -> str:
    """From 0 to 1 with a soft beginning and a soft end."""
    part = f"clip((n-({start:.2f}))/{max(1.0, length):.2f},0,1)"
    return f"(0.5-0.5*cos(PI*{part}))"


def describe_colours(stream: dict[str, object], height: int) -> Colours:
    """From the facts of ffprobe. Many files leave them out, and then the size decides."""
    transfer = {"smpte2084": "pq", "arib-std-b67": "hlg"}.get(str(stream.get("color_transfer")))
    known = {
        "bt709": "bt709",
        "smpte170m": "bt601",
        "bt470bg": "bt601",
        "bt2020nc": "bt2020",
        "bt2020c": "bt2020",
    }
    guess = "bt2020" if transfer else "bt709" if height >= 720 else "bt601"
    return Colours(
        matrix=known.get(str(stream.get("color_space")), guess),
        is_full_range=stream.get("color_range") == "pc",
        hdr=transfer,
    )
