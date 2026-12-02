"""The voice: text to 16 kHz PCM with ElevenLabs (Eleven v4 Turbo by default), streamed as it is made.

Two ways in. The brain's answer goes into a socket as the brain writes it (``stream`` → TextStream): Eleven v4 takes
text in pieces only on the Text to Dialogue socket, so the first sound comes about half a second after the first
words. Everything else — walkie's own phrases, news, and an answer whose socket gave no sound — is said whole over
HTTP (``speech``). Short phrases walkie says often («Yes?», «One sec.») are made once per voice and kept on disk: they
play at once and cost nothing after the first time. Any ElevenLabs voice works — pick one in their Voice Library and
set ``WALKIE_VOICE`` to its id. Eleven v3/v4 voices take audio tags like ``[deadpan]``; for other models walkie
removes them before speaking.

To use another text-to-speech: a class with ``tags``, ``speech(text) -> Iterator[bytes]`` (16 kHz mono int16) and
``stream()`` (None when it has no socket), and a line in ``make_voice``.
"""
from __future__ import annotations

import base64
import bisect
import hashlib
import json
import logging
import os
import queue
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Protocol
from urllib.parse import urlencode

import httpx
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect as ws_connect

log = logging.getLogger("walkie")

URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice}/stream"
STREAM_URL = "wss://api.elevenlabs.io/v1/text-to-dialogue/stream-input"
STREAM_MODEL = "eleven_v4_turbo"
SHORT_CHARS = 40
CONNECT_S = 5.0
KEEP_ALIVE_S = 10.0  # ElevenLabs closes the socket after 20 s without a message: the brain may think that long
# The first sound comes about half a second after the first words. Words that got no sound in FIRST_SOUND_S are said
# the plain way instead; no sound and no end for STREAM_WAIT_S in the middle of an answer means the socket is dead
FIRST_SOUND_S = 6.0
STREAM_WAIT_S = 15.0
STREAM_IDLE_S = 60.0  # no words this long: whatever forgot the socket, it lets itself go
STREAM_FRAME = 16 * 1024 * 1024  # one message of sound may be this big (websockets' own limit is 1 MiB)


class Voice(Protocol):
    tags: bool

    def speech(self, text: str) -> Iterator[bytes]: ...

    def stream(self) -> TextStream | None: ...


class StreamFailed(Exception):
    """The voice's socket gave no sound: it did not open, ElevenLabs refused, or the words got none in time."""


class TextStream:
    """One answer made into speech as the brain writes it.

    The socket is opened at once — while the brain is still thinking — in a thread of its own; words fed before it
    opens wait and go in their order. ``chunks(halt)`` gives 16 kHz PCM as it comes and ends at once when ``halt`` is
    set (your voice); it raises StreamFailed when nothing sounded at all — the socket did not open, ElevenLabs
    refused, or the words got no sound in ``first_s`` — so walkie says the answer the plain way. Each character's
    timing comes back with the sound, counted from the start of its own message's sound, so ``spoken(played_s)``
    tells how much of the answer had begun by a moment of sound: what you heard when your voice cut it. ``broken`` —
    the sound ended without ElevenLabs' last word (the connection dropped): the rest was never made. ``close()``
    stops everything at once. The key goes in the connection's header, never in a message."""

    def __init__(self, key: str, voice: str, model: str = STREAM_MODEL, connect: Callable | None = None,
                 open_s: float = CONNECT_S, keep_alive_s: float = KEEP_ALIVE_S, wait_s: float = STREAM_WAIT_S,
                 idle_s: float = STREAM_IDLE_S, first_s: float = FIRST_SOUND_S) -> None:
        self._key, self._voice, self._model, self._connect = key, voice, model, connect
        self._open_s, self._keep_alive_s, self._wait_s, self._idle_s = open_s, keep_alive_s, wait_s, idle_s
        self._first_s = first_s
        self._outbox: queue.Queue = queue.Queue()  # what to send; None — nothing more
        self._sound: queue.Queue = queue.Queue()  # PCM; None — the end; an exception — the failure
        self._closed = threading.Event()
        self._lock = threading.Lock()
        self._ws = None
        self._starts: list[float] = []  # each character's start, ms of sound from the first
        self._heard_ms = 0.0  # the sound received so far
        self._fed_at: float | None = None  # when its first words were handed in
        self.failed = False
        self.broken = False
        threading.Thread(target=self._run, name="voice-socket", daemon=True).start()

    def feed(self, text: str) -> None:
        if text and not self._closed.is_set():
            if self._fed_at is None:
                self._fed_at = time.monotonic()
            self._outbox.put({"inputs": [{"text": text, "voice_id": self._voice}]})

    def flush(self) -> None:
        """Make what it holds now: a sentence has ended."""
        if not self._closed.is_set():
            self._outbox.put({"flush": True})

    def end(self) -> None:
        """All of the answer has come: the rest is made, then the sound ends."""
        if not self._closed.is_set():
            self._outbox.put({"close_socket": True})

    def close(self) -> None:
        """Stops at once (your voice cut the answer): nothing more is sent or played."""
        self._closed.set()
        self._outbox.put(None)
        self._sound.put(None)
        with self._lock:
            ws = self._ws
        if ws is not None:
            try:
                ws.close()
            except Exception:  # noqa: BLE001 - it is being let go either way
                log.debug("the voice's socket did not close cleanly", exc_info=True)

    def chunks(self, halt: threading.Event | None = None) -> Iterator[bytes]:
        got, began = False, time.monotonic()
        last = began
        while True:
            try:
                item = self._sound.get(timeout=0.05)
            except queue.Empty:
                if halt is not None and halt.is_set():  # your voice: the player must not wait for the next sound
                    return
                now = time.monotonic()
                fed = self._fed_at
                if not got and fed is not None and now - max(fed, began) > self._first_s:
                    self.close()
                    self.failed = True
                    raise StreamFailed(f"no sound in {self._first_s:.0f} s of the words") from None
                if got and now - last > self._wait_s:
                    log.warning("the voice's socket: no sound and no end of it for %.0f s", self._wait_s)
                    self.broken = True
                    self.close()
                    return
                continue
            if item is None:
                return
            if isinstance(item, BaseException):
                if got:  # some of it sounded: the rest was never made (``broken``); the phrase is not said twice
                    log.warning("the voice's socket broke off: %s", item)
                    self.broken = True
                    return
                raise item
            got, last = True, time.monotonic()
            yield item

    def spoken(self, played_s: float) -> int | None:
        """How many characters of what was fed had begun by ``played_s`` of its sound — begun before it, not at it:
        at 0 s nothing was heard; None — no timings came."""
        with self._lock:
            if not self._starts:
                return None
            return bisect.bisect_left(self._starts, played_s * 1000.0)

    # --- inside ---

    def _run(self) -> None:
        try:
            self._serve()
        except Exception as error:  # noqa: BLE001 - whatever broke in this thread is a failure said aloud the plain
            self._fail(StreamFailed(f"{type(error).__name__}: {error}"))  # way, never a silence nobody ends
            self.close()

    def _serve(self) -> None:
        query = urlencode({"model_id": self._model, "output_format": "pcm_16000", "sync_alignment": "true"})
        try:
            ws = (self._connect or ws_connect)(f"{STREAM_URL}?{query}", additional_headers={"xi-api-key": self._key},
                                               open_timeout=self._open_s, max_size=STREAM_FRAME)
        except Exception as error:  # noqa: BLE001 - no socket: walkie says the answer the plain way
            self._fail(StreamFailed(f"{type(error).__name__}: {error}"))
            return
        with self._lock:
            self._ws = ws
        if self._closed.is_set():
            self.close()
            return
        try:
            ws.send(json.dumps({"voices": [self._voice]}))
        except Exception as error:  # noqa: BLE001
            self._fail(StreamFailed(f"{type(error).__name__}: {error}"))
            return
        threading.Thread(target=self._read, args=(ws,), name="voice-socket-read", daemon=True).start()
        last = time.monotonic()
        while not self._closed.is_set():
            try:
                message = self._outbox.get(timeout=self._keep_alive_s)
                last = time.monotonic()
            except queue.Empty:
                if time.monotonic() - last > self._idle_s:
                    log.warning("the voice's socket: no words for %.0f s — let go", self._idle_s)
                    self.close()
                    return
                message = {"keep_alive": True}  # the brain is still thinking: the socket must not close under it
            if message is None or self._closed.is_set():
                return
            try:
                ws.send(json.dumps(message))
            except (ConnectionClosed, OSError) as error:
                log.warning("the voice's socket did not take a message: %s", error)
                return
            if message.get("close_socket"):
                return

    def _read(self, ws) -> None:
        got = final = False
        try:
            while not self._closed.is_set():
                try:
                    raw = ws.recv()
                except ConnectionClosed:
                    break
                try:
                    message = json.loads(raw)
                except (TypeError, ValueError):
                    continue
                if not isinstance(message, dict):
                    continue
                if message.get("error"):
                    failure = StreamFailed(f"{message.get('error')}: {message.get('message')}")
                    if not got:
                        self._fail(failure)
                        return
                    log.warning("ElevenLabs stopped the answer: %s", failure)
                    break
                if message.get("audio"):
                    pcm = base64.b64decode(message["audio"])
                    self._time(message.get("alignment"), len(pcm))
                    got = True
                    self._sound.put(pcm)
                if message.get("is_final"):
                    final = True
                    break
        except Exception as error:  # noqa: BLE001 - whatever broke it, the sound ends here
            log.warning("the voice's socket broke off: %s", error)
        if not final and not self._closed.is_set():
            self.broken = True  # the sound ended without ElevenLabs' last word: the rest was never made
        self._sound.put(None)

    def _time(self, alignment, size: int) -> None:
        """Each character's start in the sound as a whole: its chunk's own timing after the sound before it."""
        with self._lock:
            offset = self._heard_ms
            self._heard_ms += size / 32.0  # 16 kHz, two bytes a sample: 32 bytes a millisecond
            if not isinstance(alignment, dict):
                return
            last = self._starts[-1] if self._starts else 0.0
            for start in alignment.get("char_start_times_ms") or []:
                try:
                    last = max(last, offset + float(start))
                except (TypeError, ValueError):
                    continue
                self._starts.append(last)

    def _fail(self, error: Exception) -> None:
        self.failed = True
        log.warning("the voice's socket: %s", error)
        self._sound.put(error)


class ElevenVoice:
    def __init__(self, key: str, voice: str, model: str, cache: Path | None = None,
                 client: httpx.Client | None = None) -> None:
        self._key, self._voice, self._model = key, voice, model
        self._cache = Path(cache) if cache else None
        self._client = client or httpx.Client(timeout=httpx.Timeout(30.0, connect=CONNECT_S))
        self._short: dict[str, bytes] = {}
        self.tags = model.startswith(("eleven_v3", "eleven_v4"))

    def stream(self) -> TextStream | None:
        """A socket for one answer the brain is about to write; None for a model that takes no text in pieces there
        (its answers are said whole)."""
        if not self._model.startswith("eleven_v4"):
            return None
        return TextStream(self._key, self._voice, self._model)

    def speech(self, text: str) -> Iterator[bytes]:
        if text in self._short or self._load(text):
            yield self._short[text]
            return
        made: list[bytes] = []
        body = {"text": text, "model_id": self._model}
        with self._client.stream("POST", URL.format(voice=self._voice), params={"output_format": "pcm_16000"},
                                 headers={"xi-api-key": self._key}, json=body) as reply:
            if reply.status_code != 200:
                reply.read()
                raise RuntimeError(f"ElevenLabs answered HTTP {reply.status_code}: {reply.text[:200]}")
            for chunk in reply.iter_bytes():
                made.append(chunk)
                yield chunk
        if len(text) <= SHORT_CHARS:  # kept only when made to the end
            self._short[text] = b"".join(made)
            self._store(text)

    def _file(self, text: str) -> Path | None:
        if self._cache is None:
            return None
        digest = hashlib.sha256(f"{self._model}\n{text}".encode()).hexdigest()[:20]
        return self._cache / f"{self._voice}-{digest}.pcm"

    def _load(self, text: str) -> bool:
        path = self._file(text)
        try:
            if path is not None and path.is_file():
                self._short[text] = path.read_bytes()
                return True
        except OSError:
            pass
        return False

    def _store(self, text: str) -> None:
        path = self._file(text)
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_bytes(self._short[text])
            os.replace(temporary, path)
        except OSError:
            log.warning("the phrase «%s» was not kept", text)


def make_voice(config) -> Voice:
    return ElevenVoice(config.elevenlabs_key, config.voice, config.tts_model, cache=config.home / "phrases")
