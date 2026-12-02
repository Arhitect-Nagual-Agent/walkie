"""The voice made as the brain writes: ElevenLabs' Text to Dialogue socket.

Eleven v4 Turbo takes text in pieces only on /v1/text-to-dialogue/stream-input (ElevenLabs' docs, «TTS vs TTD
WebSockets»). The socket opens while the brain still thinks; each character's timing comes back with the sound,
relative to its chunk. The socket here is a fake."""
import base64
import json
import queue
import threading
import time

import pytest
from websockets.exceptions import ConnectionClosedOK

from walkie.tts import ElevenVoice, StreamFailed, TextStream

VOICE = "onwK4e9ZLuTAKqWW03F9"
KEY = "key-of-the-voice"


def audio(pcm: bytes, chars: str = "", starts=()):
    message = {"audio": base64.b64encode(pcm).decode("ascii")}
    if chars:
        message["alignment"] = {"chars": list(chars), "char_start_times_ms": list(starts),
                                "char_durations_ms": [40] * len(chars)}
    return json.dumps(message)


FINAL = json.dumps({"is_final": True})


class Socket:
    """ElevenLabs' end: what it was sent; ``replies`` are given once «close_socket» came (or at once: ``eager``)."""

    def __init__(self, replies=(), eager=False, refuse=None):
        self.sent, self.headers, self.url, self.options = [], None, None, {}
        self._replies, self._refuse = list(replies), refuse
        self._out: queue.Queue = queue.Queue()
        self.closed = threading.Event()
        if eager:
            self._release()

    def _release(self):
        for reply in self._replies:
            self._out.put(reply)
        self._replies = []

    def send(self, text):
        if self.closed.is_set():
            raise ConnectionClosedOK(None, None)
        message = json.loads(text)
        if self._refuse is not None and "inputs" in message:
            raise self._refuse
        self.sent.append(message)
        if message.get("close_socket"):
            self._release()

    def recv(self, timeout=None):
        while True:
            if self.closed.is_set():
                raise ConnectionClosedOK(None, None)
            try:
                return self._out.get(timeout=0.02)
            except queue.Empty:
                continue

    def close(self):
        self.closed.set()


def connect_to(socket, fail=None):
    def connect(url, additional_headers=None, open_timeout=None, **options):
        socket.url, socket.headers, socket.options = url, additional_headers, options
        if fail is not None:
            raise fail
        return socket
    return connect


def stream_on(socket, fail=None, **kw):
    return TextStream(KEY, VOICE, connect=connect_to(socket, fail), **kw)


def gathered(stream, timeout=3.0):
    out, done = [], threading.Event()

    def take():
        try:
            out.extend(stream.chunks())
        except Exception as error:  # noqa: BLE001
            out.append(error)
        finally:
            done.set()
    threading.Thread(target=take, daemon=True).start()
    assert done.wait(timeout), "the sound never ended"
    return out


def test_the_voice_goes_first_then_the_words_and_the_sound_comes_back():
    socket = Socket([audio(b"\x01\x00" * 160), audio(b"\x02\x00" * 160), FINAL])
    stream = stream_on(socket)
    stream.feed("The backend does nothing.")
    stream.flush()
    stream.feed(" Docs are silent.")
    stream.end()
    assert gathered(stream) == [b"\x01\x00" * 160, b"\x02\x00" * 160]
    assert socket.sent == [{"voices": [VOICE]},
                           {"inputs": [{"text": "The backend does nothing.", "voice_id": VOICE}]},
                           {"flush": True},
                           {"inputs": [{"text": " Docs are silent.", "voice_id": VOICE}]},
                           {"close_socket": True}]
    assert "eleven_v4_turbo" in socket.url and "pcm_16000" in socket.url and "sync_alignment=true" in socket.url


def test_the_key_goes_in_the_header_never_in_a_message():
    socket = Socket([FINAL])
    stream = stream_on(socket)
    stream.feed("Yes.")
    stream.end()
    gathered(stream)
    assert socket.headers == {"xi-api-key": KEY}
    assert KEY not in json.dumps(socket.sent)


def test_a_socket_that_does_not_open_gives_no_sound_and_says_why():
    stream = stream_on(Socket(), fail=OSError("no route to host"))
    stream.feed("The backend does nothing.")
    stream.end()
    out = gathered(stream)
    assert len(out) == 1 and isinstance(out[0], StreamFailed) and "no route to host" in str(out[0])
    assert stream.failed


def test_an_error_of_elevenlabs_before_any_sound_is_a_failure():
    socket = Socket([json.dumps({"error": "quota_exceeded", "message": "no credits", "code": 1008})])
    stream = stream_on(socket)
    stream.feed("Done.")
    stream.end()
    out = gathered(stream)
    assert isinstance(out[-1], StreamFailed) and "quota_exceeded" in str(out[-1])


def test_what_had_begun_by_a_moment_is_known_from_the_characters_timing():
    # each chunk's timings are its own: the sound before it is added
    socket = Socket([audio(b"\x00\x00" * 3200, "Bac", (0, 40, 80)),  # 200 ms of sound
                     audio(b"\x00\x00" * 3200, "ken", (0, 50, 100)),
                     FINAL])
    stream = stream_on(socket)
    stream.feed("Backen")
    stream.end()
    gathered(stream)
    assert stream.spoken(0.09) == 3 and stream.spoken(0.26) == 5 and stream.spoken(5.0) == 6
    # a character is heard once its sound has begun: cut at the very start (the review of 02.12), none of it was
    assert stream.spoken(0.0) == 0 and stream.spoken(0.04) == 1 and stream.spoken(0.041) == 2


def test_without_timings_nothing_is_claimed():
    socket = Socket([audio(b"\x00\x00" * 320), FINAL])
    stream = stream_on(socket)
    stream.feed("Yes.")
    stream.end()
    gathered(stream)
    assert stream.spoken(1.0) is None


def test_a_long_wait_for_the_brains_words_keeps_the_socket_alive():
    # ElevenLabs closes the socket after 20 s without a message: the brain may think that long before its words
    socket = Socket([FINAL])
    stream = stream_on(socket, keep_alive_s=0.05)
    time.sleep(0.3)
    stream.feed("Yes.")
    stream.end()
    gathered(stream)
    assert {"keep_alive": True} in socket.sent
    assert socket.sent.index({"keep_alive": True}) < socket.sent.index({"close_socket": True})


def test_words_that_get_no_sound_are_a_failure_soon_not_a_long_silence():
    # ElevenLabs speaks about half a second after the words: with no sound in first_s the answer is said the plain way
    socket = Socket()  # takes the words and gives nothing back
    stream = stream_on(socket, first_s=0.3)
    stream.feed("The backend does nothing and has been silent for twenty-one hours.")
    started = time.monotonic()
    out = gathered(stream, timeout=3)
    assert len(out) == 1 and isinstance(out[0], StreamFailed) and time.monotonic() - started < 1.5
    assert socket.closed.is_set()


def test_the_wait_for_the_brains_first_words_is_not_that_failure():
    socket = Socket([audio(b"\x01\x00" * 160), FINAL])
    stream = stream_on(socket, first_s=0.2)
    threading.Timer(0.5, lambda: (stream.feed("Yes."), stream.end())).start()  # the brain was slow, not the voice
    assert gathered(stream, timeout=3) == [b"\x01\x00" * 160]


def test_your_voice_ends_the_wait_for_sound_at_once():
    # the player takes the next sound only when it comes: a wait your voice does not end would keep the answer's
    # thread — and with it what you heard of the answer — hanging
    socket = Socket()
    stream = stream_on(socket)
    stream.feed("The backend does nothing.")
    halt, out, errors = threading.Event(), [], []

    def take():
        try:
            out.extend(stream.chunks(halt))
        except Exception as error:  # noqa: BLE001
            errors.append(error)
    taker = threading.Thread(target=take, daemon=True)
    taker.start()
    time.sleep(0.15)
    assert taker.is_alive()  # waiting for the sound
    halt.set()
    taker.join(1.0)
    assert not taker.is_alive() and out == [] and errors == []


def test_a_failure_inside_the_sockets_own_thread_is_a_failure_not_a_silence():
    stream = stream_on(Socket([FINAL], refuse=RuntimeError("the socket is in a bad state")))
    stream.feed("Done.")
    stream.end()
    started = time.monotonic()
    out = gathered(stream, timeout=3)
    assert isinstance(out[-1], StreamFailed) and "bad state" in str(out[-1]) and time.monotonic() - started < 1.5


def test_a_socket_that_ended_without_its_last_word_is_known_as_broken():
    whole = stream_on(Socket([audio(b"\x01\x00" * 160), FINAL]))
    whole.feed("Yes.")
    whole.end()
    gathered(whole)
    assert whole.broken is False
    socket = Socket([audio(b"\x01\x00" * 160)], eager=True)
    cut = stream_on(socket)
    cut.feed("The backend does nothing.")
    time.sleep(0.2)
    socket.close()  # the connection dropped in the middle of the answer
    assert gathered(cut) == [b"\x01\x00" * 160]
    assert cut.broken is True


def test_a_big_frame_of_sound_does_not_break_the_connection():
    socket = Socket([FINAL])
    stream = stream_on(socket)
    stream.end()
    gathered(stream)
    assert socket.options.get("max_size", 0) >= 8 * 1024 * 1024  # websockets' own limit is 1 MiB a message


def test_a_socket_given_no_words_for_too_long_lets_itself_go():
    # whatever forgot it, a socket must not stay open for ever: no words for idle_s — it closes itself
    socket = Socket()
    stream = stream_on(socket, keep_alive_s=0.05, idle_s=0.3)
    assert gathered(stream, timeout=3) == []
    assert socket.closed.is_set()


def test_closing_it_ends_the_sound_at_once():
    socket = Socket()  # ElevenLabs is still making it
    stream = stream_on(socket)
    stream.feed("The backend does nothing and has been silent for twenty-one hours.")
    started = time.monotonic()
    out: list = []
    taker = threading.Thread(target=lambda: out.extend(stream.chunks()), daemon=True)
    taker.start()
    time.sleep(0.1)
    stream.close()
    taker.join(2.0)
    assert not taker.is_alive() and time.monotonic() - started < 1.5 and socket.closed.is_set()
    stream.feed("more")  # after the close nothing goes anywhere, nothing fails
    assert {"inputs": [{"text": "more", "voice_id": VOICE}]} not in socket.sent


@pytest.mark.parametrize("pieces", [["Yes."], ["The backend", " does nothing"]])
def test_words_fed_before_the_socket_opened_are_not_lost(pieces):
    gate = threading.Event()
    socket = Socket([FINAL])

    def slow(url, additional_headers=None, open_timeout=None, **options):
        gate.wait(2)
        return socket
    stream = TextStream(KEY, VOICE, connect=slow)
    for piece in pieces:
        stream.feed(piece)
    stream.end()
    gate.set()
    gathered(stream)
    assert [m["inputs"][0]["text"] for m in socket.sent if "inputs" in m] == pieces


def test_the_voice_opens_its_socket_for_eleven_v4_only(monkeypatch, tmp_path):
    socket = Socket([FINAL])
    monkeypatch.setattr("walkie.tts.ws_connect", connect_to(socket))
    stream = ElevenVoice(KEY, VOICE, "eleven_v4_turbo", cache=tmp_path).stream()
    stream.feed("Yes.")
    stream.end()
    assert gathered(stream) == [] and socket.sent[0] == {"voices": [VOICE]}
    # another model has no socket that takes text in pieces: its answers are said whole, as before
    assert ElevenVoice(KEY, VOICE, "eleven_flash_v2_5", cache=tmp_path).stream() is None
