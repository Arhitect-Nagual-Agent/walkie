"""An answer the brain is still writing, said as it comes.

ElevenLabs' own agents stream the model's words into the speech as they come — «the assistant starts speaking after
receiving enough words and a comma from the language model, rather than waiting for complete sentences». walkie does
the same: the words go to the voice's socket (walkie.tts.TextStream) as the brain writes them, by whole words, cleaned
the way a whole answer would be (``clean`` — walkie.brain.for_speech: keys hidden by their value, no mail address, no
markdown, one voice tag); a sentence's end makes the voice make what it holds. Only text up to its last space is
cleaned and sent, and nothing inside a bracket or a code fence still open: a key the stream cut in two never reaches
ElevenLabs half-hidden. A JSON after the words (the brain is told: words, or a JSON alone) is neither said nor done —
it is kept in ``unsaid`` for the log.

Your voice over the answer (walkie.radio): ``cut`` closes the socket and says what you heard — by the timing of each
character ElevenLabs gave back, else by time. The brain may write on meanwhile: its words are kept (``rest``), not
said.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable

log = logging.getLogger("walkie")

# Two short sentences are what is said, not a page. Words said as they come cannot be taken back, so the answer ends
# at the first sentence end past LIMIT — and, if no sentence ends, at a word by HARD.
LIMIT, HARD = 280, 420
CHARS_PER_S = 14.0  # a voice says about this many characters a second (some 150 words a minute)
FLUSH_MIN = 12  # a sentence's end flushes the voice unless fewer characters than this came since the last flush
UNSAID = re.compile(r"\{\s*\"|```\s*json", re.I)  # a JSON after the words: not said
ENDS = re.compile(r"[.!?…]+[\"'»”)\]]*(?=\s|$)")  # a sentence's end, its closing quote with it
STARTS = re.compile(r"[.!?…]+[\"'»”)\]]*\s+")  # where the next sentence begins
MARKER = re.compile(r"[-*•]|\d+[.)]|#{1,6}")  # a line that is so far only this may be a list's or a heading's mark


class Speech:
    """``stream`` — the voice's socket (feed, flush, end, close, spoken(played_s) → characters begun); None: the
    words are only gathered and said whole at the end."""

    def __init__(self, stream=None, clean: Callable[[str], str] = lambda text: text, limit: int = LIMIT,
                 clock: Callable[[], float] = time.monotonic, hard: int = HARD) -> None:
        self.stream = stream
        self._clean, self._limit, self._hard, self._clock = clean, limit, max(hard, limit), clock
        self._lock = threading.Lock()
        self._done = threading.Event()
        self._raw = ""  # what the brain wrote
        self._seen = ""  # its words cleaned, as of the last look
        self._said = ""  # its words as the voice gets them, cleaned: what is — or would be — said
        self._full = False  # the limit is reached: nothing more is said
        self._quiet = False  # cut, or not to be said: nothing more goes to the voice
        self._ended = False  # the voice has been told that this is all
        self._since_flush = 0
        self._cut_at = 0
        self.failed = False  # the brain broke off
        self.first_at: float | None = None  # when its first words came
        self.heard: str | None = None  # what you heard before your voice cut it; None — not cut
        self.unsaid = ""  # what the brain wrote after its words that is not said (a JSON)

    # --- the brain's side ---

    def add(self, delta: str) -> None:
        """More of the brain's words."""
        with self._lock:
            if self._done.is_set():
                return
            self._raw += delta
            if self.first_at is None and self._raw.strip():
                self.first_at = self._clock()
            if self._full:
                return
            raw = self._words(self._raw)
            new, quiet, full = self._advance(raw[:_safe_end(raw)]), self._quiet, self._full
        if new and not quiet:
            self._send(new)
        if full and not quiet:  # the limit: what the voice holds is made now, not at the brain's own end
            self._end_voice()

    def end(self, failed: bool = False) -> None:
        """The brain has finished (or broke off, ``failed``): the rest of its words is said, the voice told that is
        all."""
        with self._lock:
            if self._done.is_set():
                return
            raw = self._words(self._raw)
            new = "" if self._full else self._advance(raw)
            self.failed, quiet = failed, self._quiet
            self._done.set()
        if new and not quiet:
            self._send(new)
        if not quiet:
            self._end_voice()

    # --- the radio's side ---

    @property
    def done(self) -> bool:
        return self._done.is_set()

    def text(self, timeout: float | None = None) -> str:
        """The answer whole as it is said (cleaned) — once the brain has finished; after ``timeout``, what there is."""
        self._done.wait(timeout)
        with self._lock:
            return self._said

    def cut(self, played_s: float) -> str:
        """Your voice cut it ``played_s`` of sound into it: the socket is closed, nothing more is said; returns what
        you heard — the words begun by then."""
        with self._lock:
            self._quiet = True
            said = self._said
            count = None
            if self.stream is not None:
                try:
                    count = self.stream.spoken(played_s)
                except Exception:  # noqa: BLE001 - no timing: counted by time
                    log.exception("the timing of the voice could not be read")
            if count is None:
                count = int(max(0.0, played_s) * CHARS_PER_S)
            self._cut_at = max(0, min(int(count), len(said)))
            self.heard = _begun_words(said, self._cut_at)
        self._close()
        return self.heard

    def rest(self, timeout: float | None = 2.0) -> str:
        """The answer from the start of the sentence your voice cut it in."""
        text = self.text(timeout)
        starts = [0] + [found.end() for found in STARTS.finditer(text)]
        return text[max(at for at in starts if at <= self._cut_at):].strip()

    def cancel(self) -> None:
        """Not to be said at all (walkie says something else): the socket is closed."""
        with self._lock:
            self._quiet = True
        self._close()

    # --- inside ---

    def _words(self, raw: str) -> str:
        """The brain's words without the JSON it may have put after them (kept in ``unsaid``)."""
        found = UNSAID.search(raw)
        if found is None:
            return raw
        self.unsaid = raw[found.start():]
        return raw[:found.start()]

    def _advance(self, text: str) -> str:
        """``text`` cleaned; what of it is new, kept as said (under the lock). What was said is never taken back: if
        the cleaning has changed its mind about it, only what follows the change is added. The answer ends at the
        first sentence end past the limit — or at a word by the hard one."""
        try:
            cleaned = self._clean(text) if text.strip() else ""
        except Exception:  # noqa: BLE001 - what is not cleaned is not said: it may hold a key
            log.exception("the brain's words could not be cleaned: they are not said")
            return ""
        same = 0
        while same < min(len(self._seen), len(cleaned)) and self._seen[same] == cleaned[same]:
            same += 1
        new = cleaned[same:]
        if same < len(self._seen):
            log.warning("the cleaning changed words already said")
            if new and self._said and not self._said[-1].isspace() and not new[0].isspace():
                new = " " + new
        self._seen = cleaned
        whole = self._said + new
        stop = next((found.end() for found in ENDS.finditer(whole)
                     if found.end() >= max(self._limit, len(self._said))), None)
        if stop is None and len(whole) > self._hard:
            stop = max(len(self._said), whole.rfind(" ", 0, self._hard + 1))
        if stop is not None:
            new, self._full = whole[len(self._said):stop], True
        self._said += new
        return new

    def _end_voice(self) -> None:
        """The voice is told, once, that this is all: it makes what it still holds."""
        with self._lock:
            ended, self._ended = self._ended, True
        if ended or self.stream is None:
            return
        try:
            self.stream.end()
        except Exception:  # noqa: BLE001 - the voice's trouble is the voice's: the answer is whole all the same
            log.exception("the voice's socket could not be ended")

    def _send(self, new: str) -> None:
        """Into the socket — and a flush at each sentence's end, so the voice makes what it holds."""
        if self.stream is None:
            return
        try:
            start = 0
            for found in ENDS.finditer(new):
                self.stream.feed(new[start:found.end()])
                self._since_flush += found.end() - start
                start = found.end()
                if self._since_flush >= FLUSH_MIN:
                    self.stream.flush()
                    self._since_flush = 0
            if start < len(new):
                self.stream.feed(new[start:])
                self._since_flush += len(new) - start
        except Exception:  # noqa: BLE001 - the voice's trouble: the words are kept, walkie says them its own way
            log.exception("the voice's socket did not take the words")

    def _close(self) -> None:
        if self.stream is None:
            return
        try:
            self.stream.close()
        except Exception:  # noqa: BLE001
            log.exception("the voice's socket did not close")


def _safe_end(raw: str) -> int:
    """How much of the brain's words may be cleaned and said now: up to its last space, and nothing from a bracket, a
    link or a code fence still open — what is not whole yet (a key, a tag, a path) is not cleaned in halves."""
    hold = len(raw)
    fences = [found.start() for found in re.finditer("```", raw)]
    if len(fences) % 2:
        hold = fences[-1]
    opened = raw.rfind("[", 0, hold)
    if opened > raw.rfind("]", 0, hold):
        hold = opened
    target = raw.rfind("](", 0, hold)
    if target >= 0 and raw.find(")", target, hold) < 0:
        hold = max(raw.rfind("[", 0, target), 0)
    cut = max(raw.rfind(" ", 0, hold), raw.rfind("\n", 0, hold), raw.rfind("\t", 0, hold), 0)
    line = raw.rfind("\n", 0, cut) + 1
    if MARKER.fullmatch(raw[line:cut].strip()):  # «- », «1. », «# » with nothing after it yet: the cleaning takes a
        cut = line  # list's mark away only once its line has words — said before that, it would be said for good
    return cut


def _begun_words(said: str, count: int) -> str:
    """The words of ``said`` begun within its first ``count`` characters — a word begun is a word heard."""
    if count <= 0:
        return ""
    if said[count - 1].isspace():
        return said[:count].rstrip()
    end = count
    while end < len(said) and not said[end].isspace():
        end += 1
    return said[:end]
