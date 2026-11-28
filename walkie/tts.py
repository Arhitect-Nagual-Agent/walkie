"""The voice: text to 16 kHz PCM with ElevenLabs (Eleven v4 by default), streamed as it is made.

Short phrases walkie says often («Yes?», «One sec.») are made once per voice and kept on disk: they play at once and
cost nothing after the first time. Any ElevenLabs voice works — pick one in their Voice Library and set
``WALKIE_VOICE`` to its id. Eleven v3/v4 voices take audio tags like ``[deadpan]``; for other models walkie removes
them before speaking.

To use another text-to-speech: a class with ``tags`` and ``speech(text) -> Iterator[bytes]`` (16 kHz mono int16), and
a line in ``make_voice``.
"""
from __future__ import annotations

import hashlib
import logging
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Protocol

import httpx

log = logging.getLogger("walkie")

URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice}/stream"
SHORT_CHARS = 40
CONNECT_S = 5.0


class Voice(Protocol):
    tags: bool

    def speech(self, text: str) -> Iterator[bytes]: ...


class ElevenVoice:
    def __init__(self, key: str, voice: str, model: str, cache: Path | None = None,
                 client: httpx.Client | None = None) -> None:
        self._key, self._voice, self._model = key, voice, model
        self._cache = Path(cache) if cache else None
        self._client = client or httpx.Client(timeout=httpx.Timeout(30.0, connect=CONNECT_S))
        self._short: dict[str, bytes] = {}
        self.tags = model.startswith(("eleven_v3", "eleven_v4"))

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
