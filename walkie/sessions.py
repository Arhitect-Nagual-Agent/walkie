"""The eyes: what every coding-agent session is doing, read from the transcripts the agents write anyway.

Claude Code keeps a JSONL transcript per session (``~/.claude/projects/<folder>/<session id>.jsonl``), Codex one per
thread (``~/.codex/sessions/YYYY/MM/DD/rollout-<time>-<thread id>.jsonl``). Nothing is asked of the agents: the files
are read once from their end (they grow to gigabytes), then only by the bytes added since. A half-written last line
waits for the next look.

A session is ``working`` (a turn is open), ``waiting`` (it asks you something: a question at the end of its answer,
or its AskUserQuestion tool is open) or ``idle``. What changes is an Event: ``done`` — a turn of three minutes or more
ended, worth saying out loud — or ``waiting``. The first look at a file is silent: it learns the state and announces
nothing that happened before walkie started.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Literal

log = logging.getLogger("walkie")

State = Literal["working", "idle", "waiting"]

TAIL_BYTES = 2_000_000  # the first look at a transcript reads this much of its end
MAX_AGE_S = 6 * 3600  # with nothing known to be open, a transcript this fresh is a live session
FRESH_S = 120.0  # with the open sessions known (the plugin says hello), an unknown one is live only this fresh
LONG_TURN_S = 180.0  # a finished turn this long is worth announcing
STALE_TURN_S = 30 * 60  # an open turn silent for longer is not «working» any more
CLOSED_KEEP_S = 48 * 3600
CLOSED_SHOWN = 5
STEPS_KEPT = 6
TEXT_CHARS = 40_000  # an answer is kept whole (its question is at its end); an enormous one by its start and end
TEXT_HEAD = 4_000
PROMPT_CHARS = 2_000
NAME_CHARS = 50
MAX_REMAINDER = 5_000_000  # a «line» longer than this is dropped, not buffered forever
TITLE = re.compile(rb'"type":\s*"(?:ai|custom)-title"')  # Claude's own title, or yours from /rename
TITLE_CHUNK = 4_000_000  # a title not in the tail is looked for further up, this much at a time…
TITLE_SCAN_BYTES = 64_000_000  # …and no further than this
COMMAND = re.compile(r"<command-name>/?([\w:.-]+)</command-name>")
COMMAND_ARGS = re.compile(r"<command-args>(.*?)</command-args>", re.S)
PLUGIN = "walkie-link"  # the plugin puts your spoken task in as your own prompt (origin: plugin, asUser)
CODEX_TITLE = "Codex"
CODEX_INDEX = "session_index.jsonl"
CODEX_NOT_YOURS = ("Guardian review",)  # threads Codex starts to review its own work
CODEX_YOURS = ("user", "implement_todo")  # started by you: in its box, or by «Implement with Codex» on a TODO
CODEX_META_BYTES = 2_000_000
CODEX_RECENT_DAYS = 7
PARAGRAPH = re.compile(r"\n\s*\n")
CODE = re.compile(r"```.*?(?:```|$)|`[^`\n]*`", re.S)
LIST_LINE = re.compile(r"\s*(?:[-*•]|\d+[.)])\s")
QUESTION = re.compile(r"\?(?=[\s*_)\]\"'»”]|$)")  # a sentence's end, not «?page=2»
ASK_SLACK_S = 1.0  # the call that asked was made before its plugin's word; one made later is another call
# What a tool waits for your permission to do, said as a person would say it (on Windows the shell tool is «PowerShell»)
PERMISSION_WORDS = {"Bash": "to run a command", "PowerShell": "to run a command", "Edit": "to edit a file",
                    "MultiEdit": "to edit a file", "Write": "to write a file", "NotebookEdit": "to edit a notebook"}
ASKING = ("AskUserQuestion",)  # the session asks you something: a question, not a permission — its transcript tells it


def permission_words(action: str, detail: bool = False) -> str:
    """«to run a command» for a plugin's «PowerShell node --test»; with ``detail``, «to run a command (node --test)»."""
    tool, _, target = action.strip().partition(" ")
    words = PERMISSION_WORDS.get(tool, f"for {tool or 'a tool'}")
    return f"{words} ({target.strip()})" if detail and target.strip() else words


@dataclass
class Session:
    id: str
    kind: Literal["claude", "codex"] = "claude"
    title: str = ""
    cwd: str = ""
    state: State = "idle"
    last_prompt: str = ""  # what you last asked it
    last_text: str = ""  # what it last said
    steps: list[str] = field(default_factory=list)  # its last tool calls
    last_ts: float = 0.0
    turn_ts: float = 0.0  # when the current (or last) turn began
    topic: str = ""  # Codex: the name of the thread
    path: str = ""  # its transcript
    asking: str = ""  # the call it waits for your permission for, as its plugin said: «PowerShell node --test»
    asking_since: float = 0.0


@dataclass
class Event:
    kind: Literal["done", "waiting"]
    session: Session
    worked_s: float


@dataclass
class _Track:
    session: Session
    offset: int = 0
    remainder: bytes = b""
    turn_open: bool = False
    turn_start: float = 0.0
    pending: dict[str, str] = field(default_factory=dict)  # open tool calls: id → name
    issued: dict[str, float] = field(default_factory=dict)  # open tool calls: id → when the agent made it
    asked: bool = False
    alive: bool = False  # it has your words or the agent's: a file with a title alone is not a session
    marked: bool = False  # its user lines say who wrote them («origin»): then only a human's are your prompts
    whole: bool = False  # read from its first line: what was first put into it is known
    named: str = ""  # its first prompt — its name until the agent titles it
    custom: str = ""  # the name you gave it (/rename): it wins over the agent's own titles
    fresh: bool = False  # Codex: a turn has started and nothing of it is written yet


def read_new(path: Path, size: int, track: _Track, first: bool, tail_bytes: int = TAIL_BYTES) -> list[dict]:
    """The whole JSON lines added to a growing file since ``track.offset`` (on the first look: its last
    ``tail_bytes`` only). A half-written last line waits in ``track.remainder``."""
    if size < track.offset:  # rewritten from scratch
        track.offset, track.remainder, first = 0, b"", True
    start = max(0, size - tail_bytes) if first else max(track.offset, size - tail_bytes)
    skip_partial = start > track.offset or (first and start > 0)
    if skip_partial:
        track.remainder = b""
    if size <= start:
        return []
    with path.open("rb") as f:
        f.seek(start)
        chunk = f.read(size - start)
    track.offset = start + len(chunk)
    data = track.remainder + chunk
    if skip_partial:  # the read began mid-line
        data = data.split(b"\n", 1)[1] if b"\n" in data else b""
    *complete, track.remainder = data.split(b"\n")
    if len(track.remainder) > MAX_REMAINDER:
        track.remainder = b""
    lines = []
    for raw in complete:
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if isinstance(line, dict):
            lines.append(line)
    return lines


class ClaudeWatcher:
    def __init__(self, root: Path, linked: Callable[[], set[str]] = set, skip: tuple[str, ...] = (),
                 tail_bytes: int = TAIL_BYTES, asks: Callable[[], dict[str, dict]] = dict) -> None:
        """``root`` — Claude Code's projects folder; ``linked`` — the ids of the sessions whose plugin is on the link
        (their tabs are open, however long they have been silent); ``skip`` — project folder names that are not
        yours (the senior's own conversation); ``asks`` — what the sessions' plugins said waits for your permission
        (``Link.asks``): a transcript shows the call and not that it waits."""
        self.root = Path(root)
        self._linked = linked
        self._asks = asks
        self._skip = tuple(name.lower() for name in skip)  # Claude Code writes the drive letter either way
        self._tail = tail_bytes
        self._tracks: dict[Path, _Track] = {}
        self._live: set[str] = set()
        self._closed_cache: dict[Path, tuple[int, Session | None]] = {}

    def poll(self, now: float) -> tuple[list[Session], list[Event]]:
        """The live sessions (newest first) and what happened since the last poll."""
        sessions: list[Session] = []
        events: list[Event] = []
        try:
            asks = dict(self._asks())
        except Exception:  # noqa: BLE001 - the link's word is extra: without it the transcripts still tell the state
            log.exception("the sessions' asks could not be read")
            asks = {}
        for path, size in self._transcripts(now):
            track = self._tracks.get(path)
            first = track is None
            if track is None:
                track = self._tracks[path] = _Track(Session(id=path.stem, path=str(path)), whole=size <= self._tail)
            for line in read_new(path, size, track, first, self._tail):
                events.extend(_claude_line(track, line, announce=not first))
            if first and track.alive and not track.custom:
                _name_from_above(track, path, max(0, size - self._tail))
            if not track.session.title and track.whole and track.named:
                track.session.title = track.named
            track.session.state = _state(track, now, asks.get(path.stem))
            if track.alive:
                sessions.append(track.session)
        sessions.sort(key=lambda s: s.last_ts, reverse=True)
        self._live = {s.id for s in sessions}
        for gone in [p for p, t in self._tracks.items() if now - t.session.last_ts > CLOSED_KEEP_S]:
            del self._tracks[gone]  # a transcript nobody touched for two days is not followed any more
        return sessions, events

    def closed(self, now: float) -> list[Session]:
        """Sessions of the last two days that are not open any more — to be opened again by name."""
        found: list[Session] = []
        for path, size in self._files(lambda age: age <= CLOSED_KEEP_S, now):
            if path.stem in self._live:
                continue
            kept = self._closed_cache.get(path)
            if kept is None or kept[0] != size:
                track = _Track(Session(id=path.stem, path=str(path)), whole=size <= self._tail)
                for line in read_new(path, size, track, True, self._tail):
                    _claude_line(track, line, announce=False)
                if track.alive and not track.custom:
                    _name_from_above(track, path, max(0, size - self._tail))
                if track.alive and not track.session.title:
                    track.session.title = track.named
                kept = (size, replace(track.session, steps=[], state="idle") if track.alive else None)
                self._closed_cache[path] = kept
            if kept[1] is not None:
                found.append(kept[1])
        found.sort(key=lambda s: s.last_ts, reverse=True)
        return found[:CLOSED_SHOWN]

    def _transcripts(self, now: float):
        try:
            linked = set(self._linked())
        except Exception:  # noqa: BLE001 - not knowing which tabs are open must not hide the fresh sessions
            log.exception("the linked sessions could not be read")
            linked = set()
        fresh_s = FRESH_S if linked else MAX_AGE_S
        yield from self._files(lambda age: age <= fresh_s, now, keep=linked)

    def _files(self, young: Callable[[float], bool], now: float, keep: set[str] = frozenset()):
        if not self.root.is_dir():
            return
        for folder in os.scandir(self.root):
            if not folder.is_dir() or folder.name.lower() in self._skip:
                continue
            try:
                entries = list(os.scandir(folder.path))
            except OSError:
                continue
            for entry in entries:
                if not entry.name.endswith(".jsonl") or not entry.is_file():
                    continue
                stat = entry.stat()
                if young(now - stat.st_mtime) or entry.name[: -len(".jsonl")] in keep:
                    yield Path(entry.path), stat.st_size


def _claude_line(track: _Track, line: dict, announce: bool) -> list[Event]:
    if line.get("isSidechain"):  # a subagent's line
        return []
    session = track.session
    kind = line.get("type")
    ts = _timestamp(line.get("timestamp"))
    if ts:
        session.last_ts = max(session.last_ts, ts)
    if line.get("cwd"):
        session.cwd = str(line["cwd"])
    if kind in ("user", "assistant"):
        track.alive = True
    if kind == "custom-title" and line.get("customTitle"):
        track.custom = session.title = str(line["customTitle"])
    elif kind == "ai-title" and line.get("aiTitle"):
        if not track.custom:
            session.title = str(line["aiTitle"])
    elif kind == "user":
        _claude_user(track, line, ts)
    elif kind == "assistant":
        return _claude_assistant(track, line, ts, announce)
    elif kind == "system" and line.get("subtype") == "turn_duration" and track.turn_open:
        return _turn_ended(track, ts, announce)  # Claude Code's own mark of a turn's end
    return []


def _claude_user(track: _Track, line: dict, ts: float) -> None:
    content = (line.get("message") or {}).get("content")
    results = [b for b in content if isinstance(b, dict) and b.get("type") == "tool_result"] \
        if isinstance(content, list) else []
    for block in results:
        track.pending.pop(block.get("tool_use_id"), None)
        track.issued.pop(block.get("tool_use_id"), None)
    if results or line.get("toolUseResult") is not None or line.get("isMeta"):
        return
    if line.get("isCompactSummary") or line.get("isVisibleInTranscriptOnly"):
        return
    origin = line.get("origin") if isinstance(line.get("origin"), dict) else {}
    human = origin.get("kind") == "human" or (
        origin.get("kind") == "plugin" and origin.get("name") == PLUGIN and origin.get("asUser") is True)
    track.marked = track.marked or line.get("origin") is not None
    text = _text(content).strip()
    if text.startswith("<"):  # a slash command's wrapper or a system note, not your words
        named = COMMAND.match(text)
        if named and not track.named:
            args = COMMAND_ARGS.search(text)
            track.named = _name(f"/{named.group(1)} {args.group(1) if args else ''}")
        return
    if not text or (track.marked and not human):  # a hook's or a tool's user line is not your prompt
        return
    if not track.named:
        track.named = _name(text)
    session = track.session
    track.turn_open, track.turn_start, track.asked = True, ts or session.last_ts, False
    track.pending.clear()
    track.issued.clear()
    session.last_prompt, session.last_text, session.steps = text[:PROMPT_CHARS], "", []
    session.turn_ts = track.turn_start


def _claude_assistant(track: _Track, line: dict, ts: float, announce: bool) -> list[Event]:
    session = track.session
    message = line.get("message") or {}
    said = False
    for block in message.get("content") or []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and str(block.get("text", "")).strip():
            session.last_text = _kept(str(block["text"]).strip())
            said = True
        elif block.get("type") == "tool_use":
            name = str(block.get("name", ""))
            step = str((block.get("input") or {}).get("description") or name)
            session.steps = (session.steps + [step[:120]])[-STEPS_KEPT:]
            if block.get("id"):
                track.pending[block["id"]] = name
                track.issued[block["id"]] = ts or session.last_ts
    events: list[Event] = []
    stop = message.get("stop_reason")
    if stop == "tool_use" and not track.turn_open:  # the tail began in the middle of a turn
        track.turn_open, track.turn_start = True, ts or session.last_ts
        session.turn_ts = track.turn_start
    if "AskUserQuestion" in track.pending.values() and not track.asked:
        track.asked = True
        if announce:
            events.append(Event("waiting", _snapshot(session, "waiting"), (ts or 0) - track.turn_start))
    # A final answer's thinking comes in a line of its own, «end_turn» too, and its words in the next (Claude Code
    # 2.1.332, the video's run 3): the turn ends with the words — or, for an answer with none, at «turn_duration».
    if stop == "end_turn" and track.turn_open and said:
        events += _turn_ended(track, ts, announce)
    return events


def _turn_ended(track: _Track, ts: float, announce: bool) -> list[Event]:
    session = track.session
    track.turn_open = False
    track.pending.clear()
    track.issued.clear()
    worked = (ts or session.last_ts) - track.turn_start
    if announce and _asks(session.last_text):
        return [Event("waiting", _snapshot(session, "waiting"), worked)]
    if announce and worked >= LONG_TURN_S:
        return [Event("done", _snapshot(session, "idle"), worked)]
    return []


def _state(track: _Track, now: float, ask: dict | None = None) -> State:
    track.session.asking, track.session.asking_since = _asking(track, ask)
    if track.session.asking or "AskUserQuestion" in track.pending.values():
        return "waiting"
    if track.turn_open:
        return "working" if now - track.session.last_ts <= STALE_TURN_S else "idle"
    return "waiting" if _asks(track.session.last_text) else "idle"


def _asking(track: _Track, ask: dict | None) -> tuple[str, float]:
    """The call its plugin said waits for your permission, and since when — while the transcript holds no answer: a
    call of that tool made before the ask is still open, or nothing was written since (the call's own line may land
    after the plugin's word). A question in its dialog is not a permission: its transcript tells it."""
    if not ask:
        return "", 0.0
    action = str(ask.get("action") or "").strip()
    try:
        at = float(ask.get("at") or 0.0)
    except (TypeError, ValueError):
        return "", 0.0
    tool = action.split(" ")[0]
    if not tool or tool in ASKING:
        return "", 0.0
    open_call = any(name == tool and track.issued.get(call, at) <= at + ASK_SLACK_S
                    for call, name in track.pending.items())
    return (action, at) if open_call or track.session.last_ts <= at else ("", 0.0)


def _name_from_above(track: _Track, path: Path, end: int) -> None:
    """The session's name from above the part of the file that was read: the name you gave it, wherever it is, else
    the agent's newest title when the tail held none."""
    custom, ai = _titles_above(path, end)
    if custom:
        track.custom = track.session.title = custom
    elif not track.session.title:
        track.session.title = ai


def _titles_above(path: Path, end: int) -> tuple[str, str]:
    """Above the part of the file that was read (a long transcript may hold no title in its tail): the newest name
    you gave the session (/rename), and the agent's newest title. Once a name of yours is found, the rest is unread."""
    carry, scanned, ai = b"", 0, ""
    try:
        with path.open("rb") as f:
            while end > 0 and scanned < TITLE_SCAN_BYTES:
                start = max(0, end - TITLE_CHUNK)
                f.seek(start)
                data = f.read(end - start) + carry
                scanned += end - start
                lines = data.split(b"\n")
                carry = lines[0] if start > 0 else b""
                for raw in reversed(lines[1:] if start > 0 else lines):
                    if TITLE.search(raw):
                        try:
                            line = json.loads(raw)
                        except ValueError:
                            continue
                        if not isinstance(line, dict):
                            continue
                        if line.get("type") == "custom-title" and line.get("customTitle"):
                            return str(line["customTitle"]), ai
                        if line.get("type") == "ai-title" and line.get("aiTitle") and not ai:
                            ai = str(line["aiTitle"])
                if len(carry) > MAX_REMAINDER:
                    carry = b""
                end = start
    except OSError:
        log.exception("the title of %s could not be read", path.name)
    return "", ai


class CodexWatcher:
    """Codex in VS Code keeps one thread in its side bar: the newest of yours (or the one walkie opened). It is
    followed as one more session, «Codex»; your threads by name come from Codex's own index. Codex never deletes
    its rollouts, so only the folders of the last few days are looked at each second — the whole archive only when
    you open a thread by name."""

    def __init__(self, home: Path, fresh_s: float = MAX_AGE_S, tail_bytes: int = TAIL_BYTES) -> None:
        self.home = Path(home)
        self._fresh_s = fresh_s
        self._tail = tail_bytes
        self._track: _Track | None = None
        self._path: Path | None = None
        self._chosen: Path | None = None
        self._yours: dict[Path, bool] = {}
        self._ids: dict[Path, str] = {}
        self._index_mtime: float | None = None
        self._names: dict[str, str] = {}
        self._order: list[tuple[str, str]] = []

    def poll(self, now: float) -> tuple[list[Session], list[Event]]:
        path = self._thread(now)
        if path is None:
            return [], []
        try:
            stat = path.stat()
        except OSError:
            return [], []
        if now - stat.st_mtime > self._fresh_s and path != self._chosen:
            return [], []
        first = self._track is None or self._path != path or self._track.session.id != self._ids.get(path, "")
        if first:
            thread = self._ids.get(path) or "-".join(path.stem.split("-")[-5:])
            self._track = _Track(Session(id=thread, kind="codex", title=CODEX_TITLE, path=str(path)))
            self._path = path
        track = self._track
        events: list[Event] = []
        for line in read_new(path, stat.st_size, track, first, self._tail):
            events.extend(_codex_line(track, line, announce=not first))
        session = track.session
        self._read_index()
        session.topic = self._names.get(session.id, "")
        if track.turn_open:
            session.state = "working" if now - session.last_ts <= STALE_TURN_S else "idle"
        else:
            session.state = "waiting" if _asks(session.last_text) else "idle"
        return ([session] if track.alive else []), events

    def threads(self) -> list[tuple[str, str]]:
        """Your threads (id, name), newest first."""
        self._read_index()
        return list(self._order)

    def select(self, thread_id: str) -> bool:
        """The thread opened in the side bar is the one followed from now on (looked for in the whole archive)."""
        path = next((p for p in self._rollouts(days=None) if p.stem.endswith(f"-{thread_id}")), None)
        if path is None or not self._is_yours(path):
            return False
        self._chosen = path
        return True

    def _thread(self, now: float) -> Path | None:
        if self._chosen is not None and self._chosen.exists():
            return self._chosen
        for path in sorted(self._rollouts(now=now), key=_mtime, reverse=True):
            if self._is_yours(path):
                return path
        return None

    def _rollouts(self, days: int | None = CODEX_RECENT_DAYS, now: float | None = None) -> list[Path]:
        """The rollout files of the ``days`` days' folders (``sessions/YYYY/MM/DD``) up to ``now`` — the time the
        watcher is asked at, not the clock on the wall — or of all of them."""
        root = self.home / "sessions"
        if days is None:
            folders = [Path(dirpath) for dirpath, _, _ in os.walk(root)]
        else:
            now = time.time() if now is None else now
            dates = {time.strftime("%Y/%m/%d", clock(now - day * 86400)) for day in range(days)
                     for clock in (time.localtime, time.gmtime)}
            folders = [root / date for date in sorted(dates)]
        found: list[Path] = []
        for folder in folders:
            try:
                names = os.listdir(folder)
            except OSError:
                continue
            found.extend(folder / name for name in names if name.startswith("rollout-") and name.endswith(".jsonl"))
        return found

    def _is_yours(self, path: Path) -> bool:
        """Your own thread: started by you, not a subagent's or a reviewer's (its first line says)."""
        if path not in self._yours:
            try:
                with path.open("rb") as f:
                    first = json.loads(f.readline(CODEX_META_BYTES))
                payload = (first.get("payload") or {}) if first.get("type") == "session_meta" else {}
                self._yours[path] = (payload.get("thread_source", "user") in CODEX_YOURS
                                     and not payload.get("parent_thread_id"))
                if payload.get("id"):
                    self._ids[path] = str(payload["id"])
            except (OSError, ValueError, AttributeError):
                return False  # half-written yet: asked again next time
        return self._yours[path]

    def _read_index(self) -> None:
        path = self.home / CODEX_INDEX
        try:
            mtime = path.stat().st_mtime
        except OSError:
            self._names, self._order, self._index_mtime = {}, [], None
            return
        if mtime == self._index_mtime:
            return
        self._index_mtime = mtime
        latest: dict[str, tuple[str, float]] = {}
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return
        for raw in text.splitlines():
            try:
                entry = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(entry, dict):
                continue
            thread, name = str(entry.get("id") or ""), str(entry.get("thread_name") or "").strip()
            if thread and name:
                at = _timestamp(entry.get("updated_at"))
                latest[thread] = (name, max(at, latest.get(thread, ("", 0.0))[1]))
        yours = sorted(((t, n, at) for t, (n, at) in latest.items() if n not in CODEX_NOT_YOURS), key=lambda x: -x[2])
        self._order = [(t, n) for t, n, _ in yours]
        self._names = {t: n for t, n, _ in yours}


def _codex_line(track: _Track, line: dict, announce: bool) -> list[Event]:
    session = track.session
    kind, payload = line.get("type"), line.get("payload") or {}
    if not isinstance(payload, dict):
        return []
    ts = _timestamp(line.get("timestamp"))
    if ts:
        session.last_ts = max(session.last_ts, ts)
    sub = payload.get("type")
    if kind in ("session_meta", "turn_context") and payload.get("cwd"):
        session.cwd = str(payload["cwd"])
    elif kind == "event_msg" and sub == "task_started":
        track.turn_open, track.turn_start, track.fresh = True, ts or session.last_ts, True
        session.turn_ts = track.turn_start
    elif kind == "event_msg" and sub in ("task_complete", "turn_aborted"):
        return _codex_ended(track, payload, ts, announce and sub == "task_complete")
    elif kind == "response_item" and sub == "message" and payload.get("role") == "user":
        text = _codex_text(payload.get("content")).strip()
        if text and not text.startswith("<"):  # what Codex wraps in tags (environment, AGENTS.md) is not yours
            track.alive = True
            session.last_prompt = text[:PROMPT_CHARS]
            if not (track.turn_open and not track.fresh):  # mid-turn words steer that turn
                if not track.turn_open:
                    track.turn_open, track.turn_start = True, ts or session.last_ts
                    session.turn_ts = track.turn_start
                track.fresh = False
                session.last_text, session.steps = "", []
    elif kind == "response_item" and sub == "message" and payload.get("role") == "assistant":
        text = _codex_text(payload.get("content")).strip()
        if text:
            track.alive, track.fresh = True, False
            session.last_text = _kept(text)
    elif kind == "response_item" and sub in ("function_call", "custom_tool_call"):
        track.fresh = False
        session.steps = (session.steps + [str(payload.get("name") or sub)])[-STEPS_KEPT:]
    return []


def _codex_ended(track: _Track, payload: dict, ts: float, announce: bool) -> list[Event]:
    session = track.session
    if not track.turn_open:
        return []
    track.turn_open = track.fresh = False
    last = str(payload.get("last_agent_message") or "").strip()
    if last:
        track.alive = True
        session.last_text = _kept(last)
    if not announce:
        return []
    duration = payload.get("duration_ms")
    worked = duration / 1000 if isinstance(duration, int | float) else (ts or session.last_ts) - track.turn_start
    if _asks(session.last_text):
        return [Event("waiting", _snapshot(session, "waiting"), worked)]
    if worked >= LONG_TURN_S:
        return [Event("done", _snapshot(session, "idle"), worked)]
    return []


class Watchers:
    """Several watchers seen as one. A watcher that fails is logged, and the others still give their sessions."""

    def __init__(self, *watchers) -> None:
        self.watchers = watchers

    def poll(self, now: float) -> tuple[list[Session], list[Event]]:
        sessions: list[Session] = []
        events: list[Event] = []
        for watcher in self.watchers:
            try:
                found, happened = watcher.poll(now)
            except Exception:  # noqa: BLE001
                log.exception("a session watcher failed: %s", type(watcher).__name__)
                continue
            sessions.extend(found)
            events.extend(happened)
        sessions.sort(key=lambda s: s.last_ts, reverse=True)
        return sessions, events

    def closed(self, now: float) -> list[Session]:
        """Sessions closed in the last two days, to be opened again by name (Claude Code's)."""
        return self._each("closed", [], now)

    def threads(self) -> list[tuple[str, str]]:
        """Your Codex threads (id, name), newest first."""
        return self._each("threads", [])

    def select(self, thread_id: str) -> bool:
        """The Codex thread opened in the side bar is the one followed from now on."""
        return any(self._each("select", [], thread_id, flat=False))

    def _each(self, name: str, empty, *args, flat: bool = True):
        found = []
        for watcher in self.watchers:
            method = getattr(watcher, name, None)
            if method is None:
                continue
            try:
                result = method(*args)
            except Exception:  # noqa: BLE001 - a help, never a reason to fail a phrase
                log.exception("%s.%s failed", type(watcher).__name__, name)
                continue
            if flat:
                found.extend(result)
            else:
                found.append(result)
        return found or empty


def _snapshot(session: Session, state: State) -> Session:
    return replace(session, steps=list(session.steps), state=state)


def _kept(text: str) -> str:
    if len(text) <= TEXT_CHARS:
        return text
    return text[:TEXT_HEAD].rstrip() + "\n[…]\n" + text[-(TEXT_CHARS - TEXT_HEAD):].lstrip()


def _asks(text: str) -> bool:
    """The answer ends by asking you: a question in its last paragraph, or in the one above the list it ends with.
    An agent often asks, then explains — «**Do you want me to deploy?** I saw no deploy script…» (the video's run 2).
    A «?» in code or in a link asks nothing."""
    paragraphs = [p for p in PARAGRAPH.split(CODE.sub(" ", text).strip()) if p.strip()]
    if not paragraphs:
        return False
    end = paragraphs[-1:]
    if len(paragraphs) > 1 and all(LIST_LINE.match(line) for line in end[0].splitlines() if line.strip()):
        end = paragraphs[-2:]
    return any(QUESTION.search(p) for p in end)


def _name(text: str) -> str:
    """A name from a prompt's first line: no sentence end, so «Write the notes needs your permission» reads right."""
    first = text.strip().splitlines()[0] if text.strip() else ""
    return " ".join(first.split())[:NAME_CHARS].strip().rstrip(".!?…;:,").strip()


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def _codex_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(c.get("text", "")) for c in content
                         if isinstance(c, dict) and c.get("type") in ("input_text", "output_text", "text"))
    return ""


def _timestamp(value) -> float:
    if not isinstance(value, str):
        return 0.0
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0
