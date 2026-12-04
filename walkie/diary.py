"""Your diary (0.3.0, the radio's): every exchange with walkie, by day, in Markdown — a folder Obsidian opens as it
is. Off unless you turn it on (``WALKIE_DIARY=1``): it keeps what you say.

walkie's brain forgets a conversation after half an hour (walkie.brain.HISTORY_S); the diary keeps it on your disk, in
``~/.walkie/diary``: one file a day («2026-12-05.md»), a conversation under its time, your words as speech
recognition heard them, what walkie answered, what it said on its own. No key and no mail address goes in
(walkie.redact). «What did I say yesterday about the API?» reads it back (``recall``) — to the brain, as data: the
best match and the newest first.
"""
from __future__ import annotations

import datetime as dt
import logging
import re
import threading
import time
from pathlib import Path

from walkie.redact import no_mail, redact

log = logging.getLogger("walkie")

GAP_S = 600  # quiet this long between two exchanges: a new conversation, under its time
RECALL_DAYS = 7  # with no day named, this many days back are looked through
RECALL_CHARS = 3000  # what goes back to the brain, at most
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
TAG = re.compile(r"\[[a-z][a-z ]*\]\s*")  # the voice's tags («[deadpan]») are for the voice, not for the page
NESTED = "    - "
ENTRY = re.compile(r"^- \d\d:\d\d \*\*(?:You|[^*]+, on its own):\*\*")  # where an exchange begins
# the day a question names — the longer first: «day before yesterday» holds «yesterday»
DAYS_BACK = (("day before yesterday", 2), ("позавчера", 2), ("yesterday", 1), ("вчера", 1), ("today", 0),
             ("сегодня", 0))
# the words of a question about the past that name no subject — English and Russian: add your language here
ASKING = frozenset("""
what did do does i you we me my say said tell told ask asked answer answered about the a an of on in to at for and
or was were is it that this when where which morning evening night remind remember recall again ever all anything
something there earlier last today yesterday day before
что чего я ты мы мне меня тебе тебя он она они про о об обо говорил говорила говорили сказал сказала диктовал
надиктовал отправлял отправил просил просила отвечал ответил было был была были напомни вспомни помнишь утром днем
вечером ночью сегодня вчера позавчера там и а в во на по с со за к у это этом эту какой какие какая какое когда где
весь все который которые мой мое мои еще уже нибудь
""".split())


class Diary:
    def __init__(self, folder: Path, name: str = "Jarvis") -> None:
        """``folder`` — where the days are written; ``name`` — what walkie is called there (WALKIE_NAME)."""
        self.folder, self._name = Path(folder), name
        self._lock = threading.Lock()  # written from the radio's loop and from the voice's thread
        self._last: dict[Path, float] = {}  # a day's file → when its last exchange was written by this diary
        self._failed = False

    def add(self, at: float, heard: str, said: str, cut: str | None = None) -> None:
        """One exchange: your words and walkie's answer; ``cut`` — your voice cut it (what you heard of it). Words
        walkie left unanswered were not for it, and are not written. Never raises: the diary must not stop walkie."""
        yours, answer = _clean(heard), _clean(said)
        if not yours or not (answer or cut is not None):
            return
        when = _hm(at)
        lines = [f"- {when} **You:** {yours}"] + ([f"- {when} **{self._name}:** {answer}"] if answer else [])
        self._put(at, lines + ([f"{NESTED}_you cut in_"] if cut is not None else []))

    def news(self, at: float, said: str) -> None:
        """What walkie said on its own."""
        text = _clean(said)
        if text:
            self._put(at, [f"- {_hm(at)} **{self._name}, on its own:** {text}"])

    def recall(self, query: str, now: float | None = None, chars: int = RECALL_CHARS, days: int = RECALL_DAYS) -> str:
        """What the diary holds on ``query``, the best match and the newest first, ``chars`` at most — each exchange
        with its day and time. A day the question names («yesterday», «сегодня») is the day looked at, else the last
        ``days``; with no subject named («what did I say yesterday?») — all of that day."""
        words = _words(query)
        said = " ".join(words)
        back = next((offset for day, offset in DAYS_BACK if re.search(rf"\b{day}\b", said)), None)
        today = dt.datetime.fromtimestamp(time.time() if now is None else now).date()
        dates = [today - dt.timedelta(days=back)] if back is not None else [
            today - dt.timedelta(days=n) for n in range(days)]
        wanted = {w[:5] for w in words if w not in ASKING and (len(w) >= 3 or any(c.isdigit() for c in w))}
        found: list[tuple[int, str]] = []  # (how many of your words it has, the exchange) — the newest first
        for date in dates:
            for entry in reversed(_entries(self.folder / f"{date:%Y-%m-%d}.md")):
                score = len(wanted & {w[:5] for w in _words(entry)}) if wanted else 1
                if score:
                    found.append((score, f"{date:%d.%m} {entry}"))
        if not found:
            return f"Nothing in the diary on «{query}»" + (f" for {dates[0]:%d.%m}." if back is not None else ".")
        found.sort(key=lambda one: -one[0])  # the best first; among equals the newest (the sort keeps the order)
        text, total = [], 0
        for _, entry in found:
            if total + len(entry) > chars:
                if not text:
                    text.append(entry[:chars])
                break
            text.append(entry)
            total += len(entry) + 2
        return "From the diary (the best match and the newest first):\n\n" + "\n\n".join(text)

    def _put(self, at: float, lines: list[str]) -> None:
        try:
            with self._lock:
                self._write(at, lines)
        except Exception:  # noqa: BLE001 - the diary must never stop walkie
            if not self._failed:
                self._failed = True
                log.exception("the diary was not written")

    def _write(self, at: float, lines: list[str]) -> None:
        path = self.folder / f"{dt.datetime.fromtimestamp(at):%Y-%m-%d}.md"
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)  # your words: yours alone
        head = ""
        if not path.exists():
            day = dt.datetime.fromtimestamp(at)
            head = f"# {day:%d.%m.%Y}, {WEEKDAYS[day.weekday()]}\n"
        if path not in self._last or at - self._last[path] >= GAP_S:
            head += f"\n## {_hm(at)}\n\n"
        self._last[path] = at
        with path.open("a", encoding="utf-8", newline="\n") as page:
            page.write(head + "".join(line + "\n" for line in lines))


def _entries(path: Path) -> list[str]:
    """The day's exchanges in their order: your line (or walkie's news) with what follows it."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    entries: list[list[str]] = []
    for line in lines:
        if line.startswith("#") or not line.strip():
            if line.startswith("#") and entries and entries[-1]:
                entries.append([])  # a new conversation: what follows is not part of the last exchange
            continue
        if ENTRY.match(line) or not entries:
            entries.append([line])
        else:
            entries[-1].append(line)
    return ["\n".join(entry) for entry in entries if entry]


def _clean(text: str | None) -> str:
    """One line of plain words: no key, no mail address, no voice tags, no line breaks."""
    if not isinstance(text, str):
        return ""
    return " ".join(TAG.sub("", no_mail(redact(text)[0])).split())


def _hm(at: float) -> str:
    return f"{dt.datetime.fromtimestamp(at):%H:%M}"


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower().replace("ё", "е"))
