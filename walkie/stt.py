"""The ears: your words to text with ElevenLabs Scribe (realtime), over one WebSocket per phrase.

Audio goes out only after the wake word (or during an open conversation). A phrase is closed by Scribe's own voice
activity detection after a short silence; the first non-empty committed text is the result. ``commit()`` closes a
phrase on demand.

``heard()`` tells words from noise: a cough or a keyboard opens the stream, but no words come, and the radio
closes it again within seconds instead of streaming the room.

To use another speech-to-text: a class with ``open()``, ``push(pcm)``, ``result()`` (None while you talk, then the
text, "" on failure), ``heard()``, ``commit()``, ``close()`` and ``failed`` — and a line in ``make_listener``.
"""
from __future__ import annotations

import base64
import json
import threading
from collections.abc import Callable
from typing import Protocol
from urllib.parse import urlencode

URL = "wss://api.elevenlabs.io/v1/speech-to-text/realtime"
SILENCE_S = 0.8
KEYTERMS, KEYTERM_CHARS = 20, 40  # hints for names (sessions, the assistant's): a few short ones, not a URL of titles


class Listener(Protocol):
    failed: bool

    def open(self, timeout: float = 5.0) -> None: ...
    def push(self, pcm: bytes) -> None: ...
    def result(self) -> str | None: ...
    def heard(self) -> bool: ...
    def commit(self) -> None: ...
    def close(self) -> None: ...


class Scribe:
    def __init__(self, key: str, model: str = "scribe_v3_live", language: str = "", keyterms: list[str] = (),
                 silence_s: float = SILENCE_S, connect: Callable | None = None) -> None:
        self._key, self._model, self._language = key, model, language
        self._keyterms = [t.strip() for t in keyterms if t and len(t.strip()) <= KEYTERM_CHARS][:KEYTERMS]
        self._silence = silence_s
        self._connect = connect
        self._ws = None
        self._reader: threading.Thread | None = None
        self._stop = threading.Event()
        self._done = threading.Event()
        self._text = ""
        self._heard = False  # any words at all, partial or committed
        self._heard_in = ""  # the language Scribe heard the phrase in (0.3.0: walkie.lang, the brain's safe mode)
        self.failed = False

    @property
    def language(self) -> str:
        """The language the phrase was heard in, as Scribe names it («spa», «es»); before it can tell (some four words)
        — the one you set (WALKIE_LANGUAGE), "" for none."""
        return self._heard_in or self._language

    def open(self, timeout: float = 5.0) -> None:
        connect = self._connect
        if connect is None:
            from websockets.sync.client import connect
        params = [("model_id", self._model), ("audio_format", "pcm_16000"), ("commit_strategy", "vad"),
                  ("vad_silence_threshold_secs", str(self._silence)), ("include_language_detection", "true")]
        if self._language:
            params.append(("language_code", self._language))
        params += [("keyterms", term) for term in self._keyterms]
        self._ws = connect(f"{URL}?{urlencode(params)}", additional_headers={"xi-api-key": self._key},
                           open_timeout=timeout)
        self._reader = threading.Thread(target=self._read, name="scribe", daemon=True)
        self._reader.start()

    def push(self, pcm: bytes) -> None:
        self._send(pcm, commit=False)

    def commit(self) -> None:
        self._send(bytes(320), commit=True)

    def result(self) -> str | None:
        return self._text if self._done.is_set() else None

    def heard(self) -> bool:
        return self._heard

    def close(self) -> None:
        self._stop.set()
        if self._reader is not None:
            self._reader.join(timeout=1.0)
        if self._ws is not None:
            try:
                self._ws.close()
            except Exception:  # noqa: BLE001 - closing a dead socket must not break the radio
                pass

    def _send(self, pcm: bytes, commit: bool) -> None:
        if self._ws is None or self._done.is_set():
            return
        message = {"message_type": "input_audio_chunk", "audio_base_64": base64.b64encode(pcm).decode("ascii"),
                   "commit": commit, "sample_rate": 16000}
        try:
            self._ws.send(json.dumps(message))
        except Exception:  # noqa: BLE001 - a closed socket ends the phrase as a failure
            self._finish("", failed=True)

    def _read(self) -> None:
        while not self._stop.is_set() and not self._done.is_set():
            try:
                message = json.loads(self._ws.recv(timeout=0.2))
            except TimeoutError:
                continue
            except Exception:  # noqa: BLE001 - the socket closed or sent garbage
                self._finish("", failed=True)
                return
            kind = str(message.get("message_type", ""))
            text = str(message.get("text", "")).strip()
            if text:
                self._heard = True
            if message.get("language_code"):  # on the partials, once some four words tell it
                self._heard_in = str(message["language_code"])
            if kind.startswith("committed_transcript") and text:
                self._finish(text)
            elif "error" in kind:
                self._finish("", failed=True)

    def _finish(self, text: str, failed: bool = False) -> None:
        if not self._done.is_set():
            self._text, self.failed = text, failed
            self._done.set()


def make_listener(config, keyterms: list[str], silence_s: float = SILENCE_S) -> Listener:
    return Scribe(config.elevenlabs_key, config.stt_model, config.language, keyterms, silence_s=silence_s)
