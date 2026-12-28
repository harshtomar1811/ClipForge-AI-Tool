"""Recognises screen recordings and slides that also show a small camera picture.

A crop would cut off half of a slide. Without any face, such a shot gets the fitted
layout anyway. But many recordings have the presenter in a corner, and then the face
alone would mislead ClipForge.
"""

from collections.abc import Sequence

import cv2
import numpy as np

from clipforge.engines.vision.frames import Picture
from clipforge.engines.vision.tracks import Track

# On a screen, one exact colour fills a large part. In front of a camera, even a white
# wall has a thousand slightly different colours.
_ONE_COLOUR = 0.30
# Letters and lines. An empty wall or a black stage has nearly none.
_MANY_EDGES = 0.012
# A presenter in a corner is small and near a side.
_LARGEST_FACE = 0.30
_MIDDLE = (0.33, 0.67)


def looks_like_screen(pictures: Sequence[Picture], tracks: Sequence[Track]) -> bool:
    """Is this shot a screen with a presenter in a corner?"""
    if not pictures or not tracks:
        return False
    for track in tracks:
        x, _, width, height, _ = track.typical_box
        if height > _LARGEST_FACE or _MIDDLE[0] < x + width / 2 < _MIDDLE[1]:
            return False
    seen = [_describe(picture) for picture in pictures]
    colour, edges = np.median(seen, axis=0)
    return bool(colour >= _ONE_COLOUR and edges >= _MANY_EDGES)


def _describe(picture: Picture) -> tuple[float, float]:
    """How much the most common colour fills, and how much is edges."""
    coarse = (picture >> 2).reshape(-1, 3).astype(np.int32)
    counts = np.bincount(coarse[:, 0] << 12 | coarse[:, 1] << 6 | coarse[:, 2])
    edges = cv2.Canny(picture, 80, 160)
    return float(counts.max()) / len(coarse), float(np.count_nonzero(edges)) / edges.size
