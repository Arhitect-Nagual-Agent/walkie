"""The headset: a microphone that hands out 80 ms frames, and a speaker that plays a stream and can be cut short.

16 kHz mono int16 everywhere: what the wake word wants, what Scribe takes and what ElevenLabs sends back, so nothing
is ever resampled in Python.

A Bluetooth headset drops out and comes back — the main case for talking from the couch. PortAudio keeps the device
list it read at start, so a microphone that has given nothing for a few seconds is reopened from a fresh list, by its
name; the speaker is looked up by name before every phrase.
"""
from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Iterable

import numpy as np

log = logging.getLogger("walkie")

RATE = 16_000
BYTES_PER_S = RATE * 2
FRAME = 1_280  # 80 ms: one wake-word score per frame
QUEUE_FRAMES = 250  # 20 s of audio waits at most; older frames are dropped
WRITE_SAMPLES = 1_600  # the speaker is fed 100 ms at a time, so a stop is heard at once
STALL_S = 3.0  # a microphone that gave nothing for this long is reopened


def find_device(name: str, kind: str) -> int | None:
    """The first device whose name contains ``name`` (case-insensitive) and has ``kind`` («input»/«output»)
    channels; None for the system default."""
    if not name:
        return None
    import sounddevice as sd

    for index, device in enumerate(sd.query_devices()):
        if name.lower() in str(device["name"]).lower() and device[f"max_{kind}_channels"] > 0:
            return index
    raise ValueError(f"no {kind} device named like «{name}» — see `walkie devices`")


def rms(frame: np.ndarray) -> float:
    return float(np.sqrt(np.mean(frame.astype(np.float32) ** 2))) if frame.size else 0.0


class Mic:
    def __init__(self, device: str = "") -> None:
        self._name = device
        self._device = find_device(device, "input")
        self._frames: queue.Queue[np.ndarray] = queue.Queue(maxsize=QUEUE_FRAMES)
        self._stream = None
        self._last = self._reopened = time.monotonic()

    def start(self) -> None:
        import sounddevice as sd

        def callback(data, frames, time_info, status) -> None:
            self._last = time.monotonic()
            frame = data[:, 0].copy()
            try:
                self._frames.put_nowait(frame)
            except queue.Full:  # nobody reads: keep the newest
                try:
                    self._frames.get_nowait()
                except queue.Empty:
                    pass
                self._frames.put_nowait(frame)

        self._stream = sd.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME,
                                      device=self._device, callback=callback)
        self._stream.start()
        self._last = time.monotonic()

    def read(self, timeout: float = 1.0) -> np.ndarray | None:
        try:
            return self._frames.get(timeout=timeout)
        except queue.Empty:
            moment = time.monotonic()
            if self._stream is not None and moment - self._last > STALL_S and moment - self._reopened > STALL_S:
                self._reopen()
            return None

    def drain(self) -> None:
        """Drops what was heard so far (walkie's own voice, the time spent thinking)."""
        while True:
            try:
                self._frames.get_nowait()
            except queue.Empty:
                return

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None

    def _reopen(self) -> None:
        self._reopened = time.monotonic()
        log.warning("the microphone gave nothing for %.0f s — reopening it", STALL_S)
        import sounddevice as sd

        try:
            self.stop()
        except Exception:  # noqa: BLE001 - the old stream may be gone with its device
            log.debug("closing the stalled microphone failed", exc_info=True)
        try:
            sd._terminate()  # PortAudio reads the device list once: a headset that came back has a new index
            sd._initialize()
            self._device = find_device(self._name, "input")
            self.start()
        except Exception as error:  # noqa: BLE001 - said, and tried again after the next stall
            log.error("the microphone could not be reopened: %s", error)


class Speaker:
    def __init__(self, device: str = "") -> None:
        self._name = device
        find_device(device, "output")  # a wrong name is said at start, not at the first phrase
        self._cut: threading.Event | None = None
        self._lock = threading.Lock()
        self.played_s = 0.0  # the sound of this phrase (or the last one) gone to the device: what you heard of it

    def play(self, chunks: Iterable[bytes]) -> bool:
        """Plays 16 kHz int16 PCM as it arrives; True when played to the end, False when ``cut`` stopped it."""
        import sounddevice as sd

        cut = threading.Event()  # this phrase's own: a phrase cut earlier can never resume over this one
        with self._lock:
            self._cut = cut
        self.played_s, written = 0.0, 0
        carry = b""
        with sd.RawOutputStream(samplerate=RATE, channels=1, dtype="int16",
                                device=find_device(self._name, "output")) as stream:
            for chunk in chunks:
                data = carry + chunk
                usable = len(data) - len(data) % 2
                data, carry = data[:usable], data[usable:]
                for at in range(0, len(data), WRITE_SAMPLES * 2):
                    if cut.is_set():
                        stream.abort()
                        return False
                    piece = data[at:at + WRITE_SAMPLES * 2]
                    stream.write(piece)  # it waits while the device's buffer is full: written is nearly played
                    written += len(piece)
                    self.played_s = written / BYTES_PER_S
            if cut.is_set():
                stream.abort()
                return False
        return True

    def cut(self) -> None:
        """Stops what is playing (you spoke over it)."""
        with self._lock:
            if self._cut is not None:
                self._cut.set()
