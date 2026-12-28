# Two small models

Both are free to use, change and share under the MIT licence. They are part of ClipForge,
so there is nothing to download.

## yunet-2023mar.onnx

Finds faces.

- Source: https://github.com/opencv/opencv_zoo, `models/face_detection_yunet`
- Copyright (c) 2020 Shiqi Yu <shiqi.yu@gmail.com>
- SHA-256: `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4`
- The file is unchanged.

## lr-asd-ava.safetensors

Decides whether a visible face is speaking.

- Source: https://github.com/Junhua-Liao/LR-ASD, `weight/pretrain_AVA.model`, commit
  `1b6dcd2d8fc2895683de6508ec6294ec47d388ca`
- Copyright (c) 2025 Liao Junhua
- Paper: "LR-ASD: Lightweight and Robust Network for Active Speaker Detection",
  International Journal of Computer Vision, 2025
- SHA-256: `1ca086f5ad91d2eb770ed8f10ec1ec78da23a5d6d43e01dcd1b474a26932c01c`
- SHA-256 of the original file:
  `85e6c77fc981595234790d1e128ebb60352d37726b2445e0ef8891e2512fe9e3`
- The numbers are unchanged. Only their names were changed, and they were saved in a
  format that cannot contain programs. The original format can.

This version was trained on Google's AVA-ActiveSpeaker data only. The same authors offer a
second version, `finetuning_TalkSet.model`. It is not used here: it learned from the LRS3
and VoxCeleb2 collections, and LRS3 follows a licence without commercial use. It also
calls every moving mouth speech, even in complete silence.

## MIT License

Permission is hereby granted, free of charge, to any person obtaining a copy of this
software and associated documentation files (the "Software"), to deal in the Software
without restriction, including without limitation the rights to use, copy, modify, merge,
publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons
to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or
substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR
PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE
FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
DEALINGS IN THE SOFTWARE.
