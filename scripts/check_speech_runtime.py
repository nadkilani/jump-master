"""Exercise the installed onnx-asr frontend on synthetic tones, offline.

Run with the interpreter under test. The graphs come from the onnx-asr wheel.
This checks CPU inference before installing any recognition weights.
"""

import platform
from importlib.metadata import version

import numpy as np
import onnxruntime as ort
from onnx_asr.preprocessors.preprocessor import OnnxPreprocessor


def main() -> None:
    print(platform.system(), platform.machine(), platform.python_version())
    for package in ("numpy", "onnxruntime", "onnx-asr"):
        print(package, version(package))
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    # One second each of low and high tones, at the worker's 16 kHz rate.
    t = np.arange(16000) / 16000
    waves = np.array([0.5 * np.sin(2 * np.pi * hz * t) for hz in (400, 3400)], dtype=np.float32)
    lengths = np.array([16000, 16000], dtype=np.int64)
    for family in ("whisper", "nemo"):
        for bands in (80, 128):
            name = f"{family}{bands}"
            preprocess = OnnxPreprocessor(name, {"sess_options": options, "providers": ["CPUExecutionProvider"]})
            features, frames = preprocess(waves, lengths)
            # Whisper pads to 30 s. NeMo emits an extra frame past its reported length.
            count, width = (3000, 3000) if family == "whisper" else (100, 101)
            if features.shape != (2, bands, width) or frames.tolist() != [count, count]:
                raise ValueError(f"{name} unexpected dimensions {features.shape}, lengths {frames}")
            if not np.isfinite(features).all():
                raise ValueError(f"{name} returned non-finite features")
            # Use an interior frame to avoid padding. The peaks should lie in
            # opposite halves of the mel scale even with kernel rounding.
            low, high = features[:, :, 30].argmax(axis=1)
            if not low < bands // 2 <= high:
                raise ValueError(f"{name} unexpected peak bands {low}, {high}")
            print(name, features.shape, "peak bands", low, high)


if __name__ == "__main__":
    main()
