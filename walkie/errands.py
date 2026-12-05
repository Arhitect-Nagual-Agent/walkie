"""What you asked each session through walkie, kept two days (0.3.0, the radio's errands).

A session's tab gets renamed, a chat is closed and found again: «the one where we picked a laptop» is found by what
you asked it, not by its title. Each text that went into a session (walkie.hands: sent, not one only typed into its
box) is kept with its session's id and its time in ``~/.walkie/errands.json`` — walkie's own folder, yours alone —
and outlives walkie; the brain's digest tells the newest few of each session (walkie.brain). No key and no mail address
is kept (walkie.redact).
"""
from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path

from walkie.redact import no_mail, redact

log = logging.getLogger("walkie")

KEEP_S = 48 * 3600.0
TOLD = 3  # a session's newest errands told to the brain
TEXT_CHARS = 160


class Errands:
    def __init__(self, path: Path, clock: Callable[[], float] = time.time) -> None:
        self._path, self._clock = Path(path), clock
        self._lock = threading.Lock()
        self._items: list[tuple[float, str, str]] = self._load()  # (when, the session's id, what you asked)

    def add(self, session: str, text: str) -> None:
        """A text that went into ``session``. Never raises: a file that can't be written keeps nothing, stops nothing."""
        kept = " ".join(no_mail(redact(text)[0]).split())[:TEXT_CHARS]
        if not (session and kept):
            return
        with self._lock:
            now = self._clock()
            self._items = [item for item in self._items if now - item[0] <= KEEP_S] + [(now, session, kept)]
            items = list(self._items)
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        except OSError as error:
            log.warning("the errands were not kept: %s %s", type(error).__name__, error)

    def recent(self) -> dict[str, list[tuple[float, str]]]:
        """Each session's errands of the last two days, the newest first, TOLD at most."""
        now = self._clock()
        told: dict[str, list[tuple[float, str]]] = {}
        with self._lock:
            for when, session, text in reversed(self._items):
                if now - when <= KEEP_S and len(told.setdefault(session, [])) < TOLD:
                    told[session].append((when, text))
        return {session: items for session, items in told.items() if items}

    def _load(self) -> list[tuple[float, str, str]]:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [(float(item[0]), str(item[1]), str(item[2])) for item in raw if isinstance(item, list) and len(item) == 3
                and isinstance(item[0], (int, float))] if isinstance(raw, list) else []
