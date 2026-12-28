"""The shape of LR-ASD, a small neural network that sees and hears at the same time.

It gets a film of one face and the sound of the same moment, and says for every picture
whether this face is speaking. Two small encoders look at the pictures and listen to the
sound. Both results are joined, and a last part reads them in order, forwards and
backwards, because the moments before and after help to decide.

Design and trained weights: Junhua Liao and others, "LR-ASD: Lightweight and Robust
Network for Active Speaker Detection", IJCV 2025, https://github.com/Junhua-Liao/LR-ASD,
MIT licence. See `weights/README.md`.
"""

import torch
from torch import Tensor, nn


def _norm(kind: type[nn.Module], channels: int) -> nn.Module:
    return kind(channels, momentum=0.01, eps=0.001)


class _Stack(nn.Module):
    """Four filters in a row. The first two compare places, the last two compare moments."""

    def __init__(self, before: int, after: int, *, sees: bool, halves: bool = False) -> None:
        super().__init__()
        layers: list[nn.Module] = []
        steps = ((before, after // 2, 5), (after // 2, after, 3), (after, after, 5), (after,) * 2)
        for index, (width_in, width_out, *rest) in enumerate(steps):
            size = rest[0] if rest else 3
            compares_places = index < 2
            if sees:
                half = size // 2
                kernel = (1, size, size) if compares_places else (size, 1, 1)
                space = (0, half, half) if compares_places else (half, 0, 0)
                stride = (1, 2, 2) if halves and index == 0 else (1, 1, 1)
                layers.append(nn.Conv3d(width_in, width_out, kernel, stride, space, bias=False))
                layers.append(_norm(nn.BatchNorm3d, width_out))
            else:
                flat = (size, 1) if compares_places else (1, size)
                layers.append(
                    nn.Conv2d(
                        width_in, width_out, flat, padding=(flat[0] // 2, flat[1] // 2), bias=False
                    )
                )
                layers.append(_norm(nn.BatchNorm2d, width_out))
            layers.append(nn.ReLU())
        self.layers = nn.Sequential(*layers)

    def forward(self, x: Tensor) -> Tensor:
        result: Tensor = self.layers(x)
        return result


class _Weighing(nn.Module):
    """Joins two descriptions and decides how much each part of them counts."""

    def __init__(self, channels: int) -> None:
        super().__init__()
        self.attention = nn.Conv1d(channels, channels, 1, bias=False)
        self.norm = _norm(nn.BatchNorm1d, channels)

    def forward(self, a: Tensor, b: Tensor) -> Tensor:
        joined = torch.cat((a, b), 2).transpose(1, 2)
        weighed: Tensor = joined * torch.sigmoid(self.norm(self.attention(joined)))
        return weighed.transpose(1, 2)


class SpeakingNetwork(nn.Module):
    """Pictures of a face and sound in, two numbers for every picture out."""

    def __init__(self) -> None:
        super().__init__()
        shrink = nn.MaxPool3d((1, 3, 3), (1, 2, 2), (0, 1, 1))
        self.eyes = nn.Sequential(
            _Stack(1, 32, sees=True, halves=True),
            shrink,
            _Stack(32, 64, sees=True),
            shrink,
            _Stack(64, 128, sees=True),
        )
        # Four pieces of sound belong to one picture, so the sound is halved twice.
        halve = nn.MaxPool3d((1, 1, 3), (1, 1, 2), (0, 0, 1))
        self.ears = nn.Sequential(
            _Stack(1, 32, sees=False),
            halve,
            _Stack(32, 64, sees=False),
            halve,
            _Stack(64, 128, sees=False),
        )
        self.fusion = _Weighing(256)
        self.forwards = nn.GRU(256, 64, batch_first=True)
        self.backwards = nn.GRU(256, 64, batch_first=True)
        self.summary = _Weighing(128)
        self.answer = nn.Linear(128, 2)

    def forward(self, faces: Tensor, sound: Tensor) -> Tensor:
        """`faces`: batch, pictures, 112, 112, from 0 to 255. `sound`: batch, 4 x pictures, 13."""
        seen = self.eyes(((faces / 255 - 0.4161) / 0.1688).unsqueeze(1))
        seen = seen.amax((3, 4)).transpose(1, 2)
        heard = self.ears(sound.unsqueeze(1).transpose(2, 3)).mean(2).transpose(1, 2)
        both = self.fusion(heard, seen)
        ahead, _ = self.forwards(both)
        back, _ = self.backwards(both.flip(1))
        result: Tensor = self.answer(self.summary(ahead, back.flip(1)))
        return result
