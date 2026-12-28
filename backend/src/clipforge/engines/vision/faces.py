"""Finds faces in one picture.

The detector is YuNet, a very small neural network that comes from OpenCV's own model
collection. It was compared with MediaPipe on real people: both find large faces, but
MediaPipe missed most faces below 90 pixels, and YuNet still found nearly all at 25.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from clipforge.engines.vision.frames import Picture

WEIGHTS = Path(__file__).parent / "weights"

# Without this, OpenCV prints a warning about a setting that nobody uses here.
cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)

_SURE_ENOUGH = 0.6
_SAME_FACE = 0.3
_MOST_FACES = 50


@dataclass(frozen=True, slots=True)
class Face:
    """A face, from forehead to chin. All values are parts of the picture, from 0 to 1."""

    x: float
    y: float
    width: float
    height: float
    # The height of the eyes in the picture.
    eyes: float
    score: float


class FaceFinder(Protocol):
    """Anything that finds faces. Tests use a simple one, and a better one can follow."""

    def find(self, picture: Picture) -> list[Face]: ...


class YuNet:
    """https://github.com/opencv/opencv_zoo, MIT licence."""

    def __init__(self) -> None:
        # Read here and not by OpenCV, which cannot open every Windows path.
        model = np.frombuffer((WEIGHTS / "yunet-2023mar.onnx").read_bytes(), np.uint8)
        self._detector = cv2.FaceDetectorYN.create(
            "onnx",
            model,
            np.empty(0, np.uint8),
            (320, 320),
            score_threshold=_SURE_ENOUGH,
            nms_threshold=_SAME_FACE,
            top_k=_MOST_FACES,
        )
        self._size = (0, 0)

    def find(self, picture: Picture) -> list[Face]:
        height, width = picture.shape[:2]
        if (width, height) != self._size:
            self._size = (width, height)
            self._detector.setInputSize(self._size)
        _, rows = self._detector.detect(picture)
        if rows is None:
            return []
        # Each row: x, y, width, height, five points (the eyes come first), score.
        return [
            Face(
                x=float(row[0]) / width,
                y=float(row[1]) / height,
                width=float(row[2]) / width,
                height=float(row[3]) / height,
                eyes=float(row[5] + row[7]) / 2 / height,
                score=float(row[14]),
            )
            for row in rows
        ]
