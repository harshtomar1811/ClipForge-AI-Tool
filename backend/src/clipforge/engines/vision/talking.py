"""Decides for every face, 25 times a second, whether it is speaking.

A moving mouth is not enough: people chew, laugh and nod along. The model gets a small
film of the face together with the sound of the same moment, and checks whether both
belong together. The model can be replaced: everything else only knows `SpeakingModel`.
"""

import math
from collections.abc import Callable, Iterable, Sequence
from typing import Any, Protocol

import cv2
import numpy as np
import numpy.typing as npt

from clipforge.engines.speech.gpu import Attempt
from clipforge.engines.speech.voice import SAMPLE_RATE, Sound
from clipforge.engines.vision.faces import WEIGHTS
from clipforge.engines.vision.frames import Picture
from clipforge.engines.vision.tracks import Track, Values

MODEL_NAME = "LR-ASD (AVA, 1b6dcd2)"

# The model was trained with these values. They cannot be chosen.
PICTURES_PER_SECOND = 25
SOUNDS_PER_PICTURE = 4
FACE_SIZE = 112

Faces = npt.NDArray[np.uint8]
SoundTable = npt.NDArray[np.float32]

# The film is judged several times, in pieces of these lengths, and the average counts.
# Short pieces react quickly, and long ones know more.
_PIECES_SECONDS = (1, 2, 3, 4, 6)

# How far the cut-out reaches beyond the face box, and its colour outside the picture.
_MARGIN = 0.4
_OUTSIDE = 110


class SpeakingModel(Protocol):
    def judge(self, faces: Faces, sound: SoundTable) -> Values:
        """For every picture, how likely this face is speaking, from 0 to 1."""
        ...


def cut_out_faces(
    pictures: Iterable[Picture],
    tracks: Sequence[Track],
    on_progress: Callable[[int], None] = lambda _: None,
) -> list[Faces]:
    """The small film of each face: the lower part, in grey, always the same size."""
    films = [
        np.full((len(track.boxes), FACE_SIZE, FACE_SIZE), _OUTSIDE, np.uint8) for track in tracks
    ]
    places = [_steady_places(track) for track in tracks]
    for number, picture in enumerate(pictures):
        on_progress(number)
        present = [i for i, t in enumerate(tracks) if t.first <= number <= t.last]
        if not present:
            continue
        grey = np.asarray(cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY), np.uint8)
        for i in present:
            index = number - tracks[i].first
            films[i][index] = _cut_out(grey, *places[i][index])
    return films


def _steady_places(track: Track) -> Values:
    """Middle and half size of the face. Without the median, the film would shake."""
    x, y, width, height = track.boxes[:, :4].T
    rows = np.stack([x + width / 2, y + height / 2, width / 2, height / 2], axis=1)
    reach = 6
    padded = np.pad(rows, ((reach, reach), (0, 0)), mode="edge")
    windows = np.lib.stride_tricks.sliding_window_view(padded, 2 * reach + 1, axis=0)
    middle: Values = np.median(windows, axis=-1)
    return middle


def _cut_out(grey: Picture, x: float, y: float, half_width: float, half_height: float) -> Picture:
    height, width = grey.shape
    half = max(half_width * width, half_height * height)
    # The square is 1.4 times as large as the face, and reaches from its top downwards.
    # Of this square, the model sees only the middle quarter: mostly nose and mouth.
    side = 2 * half * (1 + _MARGIN)
    left = x * width - side / 2
    top = y * height - half
    scale = side / (2 * FACE_SIZE)
    corner = FACE_SIZE / 2 * scale
    # From places in the small picture to places in the large one, in one step.
    move = np.array([[scale, 0, left + corner], [0, scale, top + corner]], np.float32)
    move[:, 2] += scale / 2 - 0.5
    if scale > 1:
        # Without this, shrinking a large face would only pick single points.
        grey = _soften(grey, left, top, side, scale)
    return cv2.warpAffine(
        grey,
        move,
        (FACE_SIZE, FACE_SIZE),
        flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=_OUTSIDE,
    ).astype(np.uint8)


def _soften(grey: Picture, left: float, top: float, side: float, scale: float) -> Picture:
    """Blur only the part that is needed."""
    height, width = grey.shape
    y0, y1 = max(0, int(top)), min(height, math.ceil(top + side))
    x0, x1 = max(0, int(left)), min(width, math.ceil(left + side))
    if y0 >= y1 or x0 >= x1:
        return grey
    softened = grey.copy()
    size = max(1, round(scale))
    softened[y0:y1, x0:x1] = cv2.blur(grey[y0:y1, x0:x1], (size, size))
    return softened


def describe_sound(sound: Sound, pictures: int) -> SoundTable:
    """13 numbers for every hundredth of a second, called MFCC.

    They describe how the energy of the sound is spread over low and high tones, on the
    scale of the human ear. This is the same recipe as in the package that the model was
    trained with, python_speech_features.
    """
    step, window, size = SAMPLE_RATE // 100, SAMPLE_RATE // 40, 512
    count = pictures * SOUNDS_PER_PICTURE
    samples = np.asarray(sound, np.float64) * 32768
    needed = (count - 1) * step + window
    samples = np.pad(samples[:needed], (0, max(0, needed - len(samples))))
    # High tones are weak in speech. This makes them stronger.
    samples = np.concatenate([samples[:1], samples[1:] - 0.97 * samples[:-1]])
    pieces = np.lib.stride_tricks.sliding_window_view(samples, window)[::step][:count]
    power = np.abs(np.fft.rfft(pieces, size)) ** 2 / size
    tiny = np.finfo(float).eps
    energy = np.maximum(power.sum(1), tiny)
    bands = np.log(np.maximum(power @ _ear_filters(size).T, tiny))

    order = np.arange(13)
    places = np.arange(bands.shape[1]) + 0.5
    waves = np.cos(np.pi * order[:, None] * places / len(places)) * math.sqrt(2 / len(places))
    waves[0] /= math.sqrt(2)
    table = bands @ waves.T * (1 + 11 * np.sin(np.pi * order / 22))
    table[:, 0] = np.log(energy)
    return np.asarray(table, np.float32)


def _ear_filters(size: int, bands: int = 26) -> Values:
    """26 triangles. The ear tells low tones apart better, so those are narrower."""
    top = 2595 * math.log10(1 + SAMPLE_RATE / 2 / 700)
    tones = 700 * (10 ** (np.linspace(0, top, bands + 2) / 2595) - 1)
    corners = np.floor((size + 1) * tones / SAMPLE_RATE)
    line = np.arange(size // 2 + 1)
    filters = np.zeros((bands, len(line)))
    for i in range(bands):
        left, middle, right = corners[i : i + 3]
        up = (line >= left) & (line < middle)
        down = (line >= middle) & (line < right)
        filters[i, up] = (line[up] - left) / (middle - left)
        filters[i, down] = (right - line[down]) / (right - middle)
    return filters


class LrAsd:
    """Runs LR-ASD on the graphics card or on the processor."""

    def __init__(self, attempt: Attempt) -> None:
        import torch
        from safetensors.torch import load

        from clipforge.engines.vision.network import SpeakingNetwork

        network = SpeakingNetwork()
        weights = load((WEIGHTS / "lr-asd-ava.safetensors").read_bytes())
        missing, unknown = network.load_state_dict(weights, strict=False)
        # These counters are only used in training.
        if unknown or any("num_batches_tracked" not in name for name in missing):
            raise ValueError(f"The weights do not fit the network: {unknown or missing}")
        self._torch: Any = torch
        self._device = torch.device(attempt.device)
        self._network = network.eval().to(self._device)
        self._batch = attempt.batch_size

    def judge(self, faces: Faces, sound: SoundTable) -> Values:
        count = len(faces)
        sound = sound[: count * SOUNDS_PER_PICTURE]
        votes = [self._judge_pieces(faces, sound, seconds) for seconds in _PIECES_SECONDS]
        average = np.mean(votes, axis=0)
        chance: Values = 1 / (1 + np.exp(-average))
        return chance

    def _judge_pieces(self, faces: Faces, sound: SoundTable, seconds: int) -> Values:
        length = seconds * PICTURES_PER_SECOND
        whole = len(faces) // length
        answers = []
        for begin in range(0, whole, self._batch):
            end = min(whole, begin + self._batch)
            answers.append(self._ask(faces, sound, begin * length, end * length, end - begin))
        if len(faces) % length:
            answers.append(self._ask(faces, sound, whole * length, len(faces), 1))
        return np.concatenate(answers)

    def _ask(self, faces: Faces, sound: SoundTable, begin: int, end: int, batch: int) -> Values:
        torch = self._torch
        film = torch.from_numpy(faces[begin:end].astype(np.float32))
        table = torch.from_numpy(sound[begin * SOUNDS_PER_PICTURE : end * SOUNDS_PER_PICTURE])
        with torch.inference_mode():
            answer = self._network(
                film.reshape(batch, -1, FACE_SIZE, FACE_SIZE).to(self._device),
                table.reshape(batch, -1, 13).to(self._device),
            )
            # The difference between "speaks" and "does not speak".
            votes: Values = (answer[..., 1] - answer[..., 0]).reshape(-1).cpu().double().numpy()
        return votes
