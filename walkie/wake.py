"""The wake word, on your machine: «Hey Jarvis» scored by openWakeWord's ONNX models, run directly with onnxruntime.

Nothing leaves the computer until the wake word is heard. The feature pipeline follows openWakeWord's
``AudioFeatures._streaming_features`` (Apache-2.0, github.com/dscripka/openWakeWord): a melspectrogram over the
newest 1280 + 480 samples, ``spec / 10 + 2``, one embedding over the newest 76 mel frames, the classifier over the
newest 16 embeddings. The first scores after a reset are 0 while the buffers fill with real audio.

The models are downloaded on first run from openWakeWord's release v0.5.1 and checked against pinned SHA-256 sums.
The pretrained wake-word models are CC BY-NC-SA 4.0 (non-commercial) — they are not part of this repository. Another
wake word: train one with openWakeWord, put ``<name>.onnx`` into ``~/.walkie/models`` and set ``WALKIE_WAKE_MODEL``.
"""
from __future__ import annotations

import hashlib
import logging
from pathlib import Path

import numpy as np

log = logging.getLogger("walkie")

FRAME = 1280
CONTEXT = 480
MEL_BINS = 32
MEL_WINDOW = 76
MEL_KEEP = 970
FEATURES_KEEP = 120
WARMUP = 5
RELEASE = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/"
PINNED = {  # name → sha256 of the release's file
    "melspectrogram.onnx": "ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f",
    "embedding_model.onnx": "70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f",
    "hey_jarvis_v0.1.onnx": "94a13cfe60075b132f6a472e7e462e8123ee70861bc3fb58434a73712ee0d2cb",
}


def ensure_models(folder: Path, wake_model: str, download=None) -> list[str]:
    """Downloads the models that are missing (pinned ones only) and checks every pinned file it has.
    Returns the problems found, [] when all is well."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    problems = []
    for name in ("melspectrogram.onnx", "embedding_model.onnx", f"{wake_model}.onnx"):
        path = folder / name
        if not path.is_file():
            if name not in PINNED:
                problems.append(f"{path} is missing — put your own wake-word model there")
                continue
            log.info("downloading %s", name)
            data = (download or _download)(RELEASE + name)
            if hashlib.sha256(data).hexdigest() != PINNED[name]:
                problems.append(f"{name}: the download does not match its pinned SHA-256 — not saved")
                continue
            temporary = path.with_suffix(".part")
            temporary.write_bytes(data)
            temporary.replace(path)
        elif name in PINNED and hashlib.sha256(path.read_bytes()).hexdigest() != PINNED[name]:
            problems.append(f"{path} does not match its pinned SHA-256 — delete it to download it again")
    return problems


def _download(url: str) -> bytes:
    import httpx

    with httpx.Client(follow_redirects=True, timeout=60) as client:
        answer = client.get(url)
        answer.raise_for_status()
        return answer.content


class WakeWord:
    """Scores 80 ms frames of 16 kHz mono int16 audio for the wake word (0…1)."""

    def __init__(self, folder: Path, model: str = "hey_jarvis_v0.1") -> None:
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        cpu = ["CPUExecutionProvider"]
        folder = Path(folder)
        self._mel = ort.InferenceSession(str(folder / "melspectrogram.onnx"), options, providers=cpu)
        self._embedding = ort.InferenceSession(str(folder / "embedding_model.onnx"), options, providers=cpu)
        self._classifier = ort.InferenceSession(str(folder / f"{model}.onnx"), options, providers=cpu)
        self._input = self._classifier.get_inputs()[0].name
        self._window = int(self._classifier.get_inputs()[0].shape[1])
        self.reset()

    def reset(self) -> None:
        self._raw = np.zeros(0, dtype=np.int16)
        self._mels = np.ones((MEL_WINDOW, MEL_BINS), dtype=np.float32)
        noise = np.random.default_rng(0).integers(-1000, 1000, 16000 * 4).astype(np.int16)
        self._features = self._clip_embeddings(noise)
        self._scored = 0

    def feed(self, frame: np.ndarray) -> float:
        if frame.dtype != np.int16 or frame.shape != (FRAME,):
            raise ValueError("feed() takes one frame of 1280 int16 samples (80 ms at 16 kHz)")
        self._raw = np.concatenate((self._raw, frame))[-(FRAME + CONTEXT):]
        self._mels = np.vstack((self._mels, self._melspectrogram(self._raw)))[-MEL_KEEP:]
        window = self._mels[-MEL_WINDOW:].astype(np.float32)[None, :, :, None]
        embedding = self._embedding.run(None, {"input_1": window})[0].reshape(1, -1)
        self._features = np.vstack((self._features, embedding))[-FEATURES_KEEP:]
        features = self._features[-self._window:][None].astype(np.float32)
        score = float(self._classifier.run(None, {self._input: features})[0].reshape(-1)[0])
        self._scored += 1
        return 0.0 if self._scored <= WARMUP else score

    def _melspectrogram(self, samples: np.ndarray) -> np.ndarray:
        spec = self._mel.run(None, {"input": samples.astype(np.float32)[None, :]})[0]
        return (spec.reshape(-1, MEL_BINS) / 10 + 2).astype(np.float32)

    def _clip_embeddings(self, samples: np.ndarray) -> np.ndarray:
        mels = self._melspectrogram(samples)
        windows = [mels[i:i + MEL_WINDOW] for i in range(0, len(mels), 8) if len(mels[i:i + MEL_WINDOW]) == MEL_WINDOW]
        batch = np.array(windows, dtype=np.float32)[..., None]
        return self._embedding.run(None, {"input_1": batch})[0].reshape(len(windows), -1)
