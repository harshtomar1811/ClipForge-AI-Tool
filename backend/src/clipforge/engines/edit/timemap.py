"""Turns times of the original video into times of the finished clip, and back.

This is the only place that does this. A video can only be cut between two pictures, so
the map counts whole pictures and not milliseconds. Sound and captions follow the same
pictures. That is why they can never drift apart, however many cuts there are.
"""

import math
from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction

from clipforge.engines.speech.types import Span

# A shorter piece between two cuts would only flash up.
_FEWEST_PICTURES = 3


@dataclass(frozen=True, slots=True)
class Piece:
    """Neighbouring pictures that stay. Picture n of the video belongs to n / rate."""

    first: int
    count: int
    # The number of its first picture in the finished clip.
    place: int

    @property
    def end(self) -> int:
        return self.first + self.count


class TimeMap:
    def __init__(self, clip: Span, removed: Iterable[Span], rate: Fraction) -> None:
        self.rate = rate
        first = round(clip.start_ms * rate / 1000)
        last = max(first + 1, round(clip.end_ms * rate / 1000))
        self.pieces = _keep(first, last, self._pictures_of(removed))

    def _pictures_of(self, removed: Iterable[Span]) -> list[tuple[int, int]]:
        """Never more than what was asked for: a cut must not touch the word beside it."""
        spans = []
        for cut in removed:
            first = math.ceil(cut.start_ms * self.rate / 1000)
            end = math.floor(cut.end_ms * self.rate / 1000)
            if end > first:
                spans.append((first, end))
        return sorted(spans)

    @property
    def pictures(self) -> int:
        """The length of the finished clip."""
        return self.pieces[-1].place + self.pieces[-1].count

    @property
    def length_ms(self) -> float:
        return float(self.pictures * 1000 / self.rate)

    def time_of(self, picture: int) -> float:
        """When a picture of the original is shown there, in milliseconds."""
        return float(picture * 1000 / self.rate)

    def to_output(self, time_ms: float | Fraction) -> float | None:
        """None: this moment was cut out."""
        picture = Fraction(time_ms) * self.rate / 1000
        for piece in self.pieces:
            if picture < piece.first:
                return None
            if picture <= piece.end:
                return float((piece.place + picture - piece.first) * 1000 / self.rate)
        return None

    def near(self, time_ms: float) -> float:
        """Like `to_output`. For a moment that was cut out: the place of the cut."""
        picture = Fraction(time_ms) * self.rate / 1000
        place = Fraction(self.pictures)
        for piece in self.pieces:
            if picture <= piece.end:
                place = piece.place + max(Fraction(0), picture - piece.first)
                break
        return float(place * 1000 / self.rate)

    def to_original(self, output_ms: float) -> float:
        picture = Fraction(output_ms) * self.rate / 1000
        index = max(0, bisect_right([piece.place for piece in self.pieces], picture) - 1)
        piece = self.pieces[index]
        inside = min(max(Fraction(0), picture - piece.place), Fraction(piece.count))
        return float((piece.first + inside) * 1000 / self.rate)


def _keep(first: int, last: int, removed: list[tuple[int, int]]) -> tuple[Piece, ...]:
    pieces: list[Piece] = []
    begin = first
    for start, end in [*removed, (last, last)]:
        start, end = max(first, min(start, last)), min(end, last)
        if start - begin >= _FEWEST_PICTURES or (start == last and start > begin and not pieces):
            place = pieces[-1].place + pieces[-1].count if pieces else 0
            pieces.append(Piece(begin, start - begin, place))
        begin = max(begin, end)
    if not pieces:
        # Everything was cut out. An empty clip helps nobody.
        pieces.append(Piece(first, last - first, 0))
    return tuple(pieces)
