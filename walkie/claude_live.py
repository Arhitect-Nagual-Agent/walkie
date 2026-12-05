"""walkie's brain: one live Claude Code session on your Claude subscription, its answer streamed.

One process (``claude -p``, stream-json both ways, partial messages) with no hands of its own: no tools (``--tools
""``), no MCP servers (``--strict-mcp-config``), none of your settings, hooks or plugins (``--setting-sources
project``; and ``--safe-mode`` where your Claude Code has it, so your own CLAUDE.md and memory stay out), no transcript
(``--no-session-persistence``), no API key and nothing of the session walkie was started from
(walkie.config.own_run_env), kept off walkie's link (WALKIE_LINK=0). It can only write; walkie acts, through the gates
of walkie.brain. It is started ahead (``warm``: the wake word), let go after IDLE_S without a phrase, and replaced by
a fresh one when its talk has grown past ``context_tokens`` — a fresh one is told the talk so far in its first message.
A live session answers sooner than a Claude Code started for each phrase: nothing starts up while you wait, and the
talk stays in the model's cache.

Each answer is words or a JSON. Words (anything not opening with «{», «[{» or a code fence) come back at once as a
Speech (walkie.speech), fed as they arrive into the voice's socket, which was opened with the question; a JSON is the
actions, done through walkie.brain's gates. Each message tells the session only what is new for it: what walkie really
said since its last answer (a question of its own, a refusal, what you heard of a cut answer), your phrases that went
past it, what may be done now, then your words with the digest — after a reading, only what was read.
"""
from __future__ import annotations

import collections
import json
import logging
import os
import re
import subprocess
import threading
import time
from collections.abc import Callable, Collection
from pathlib import Path

from walkie.config import claude_flags, own_run_env
from walkie.llm import Reply, Tool
from walkie.speech import Speech

log = logging.getLogger("walkie")

IDLE_S = 300.0  # no phrase this long: the session is let go (a Claude Code process holds some 250 MB)
STALL_S = 10.0  # its words stopped this long in the middle of an answer: the turn is interrupted
WRITE_S = 60.0  # an answer being written is waited for this long in all (a long dictation comes back inside a JSON)
STOP_WAIT_S = 2.0  # an interrupted turn that has not ended by then: the process is killed
END_WAIT_S = 3.0  # Claude Code exits about a second after its input ends (2.1.334, 02.12); one that has not is killed
WATCH_S = 0.25
CONTEXT_TOKENS = 60000  # its talk has grown past this: a fresh session (its answers slow down with it)
HEARD_KEPT = 40  # what happened since its last answer, at most this many lines
STDERR_BYTES = 64_000  # Claude Code's own error text is kept up to this much, then the file starts anew
# What keeps the session's hands empty and your things out, given to every Claude Code; what an older one lacks
# (walkie.config.OPTIONAL_FLAGS) is given where its --help lists it
ALONE = ("--tools", "", "--strict-mcp-config", "--setting-sources", "project", "--no-session-persistence")
FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.I)


def _plain(text: str) -> str:
    return " ".join(text.split())


class _Turn:
    """One message and its answer: words (a Speech) or a JSON, as the model's first sign says."""

    def __init__(self, stream, deadline: float | None = None) -> None:
        self.stream = stream  # the voice's socket, opened with the question
        self.deadline = deadline  # its first sign is due by then
        self.raw = ""
        self.mode: str | None = None  # "speech" | "json"
        self.speech: Speech | None = None
        self.result: dict | None = None
        self.began = threading.Event()  # its first sign came — words or a JSON, ``mode`` says which — or it is over
        self.over = threading.Event()
        self.started = self.last = time.monotonic()  # when it was asked; when its last event came
        self.cut_at: float | None = None  # when it was interrupted


class _Session:
    def __init__(self, process, prompt: str) -> None:
        self.process, self.prompt = process, prompt
        self.turns: collections.deque[_Turn] = collections.deque()
        self.lock = threading.Lock()  # the turns
        self.writing = threading.Lock()  # one line at a time into its input
        self.alive = True
        self.fresh = True  # it has not been told the talk yet
        self.retire = False  # to be let go once its answer is over (it has read what must not stay with it)
        self.used = time.monotonic()


class LiveClaude:
    def __init__(self, workdir: Path, exe: Callable[[], str | None], model: str = "opus", effort: str = "low",
                 popen: Callable = subprocess.Popen, voice: Callable[[], object] | None = None,
                 clean: Callable[[str], str] = _plain, flags: Callable[[str], Collection[str]] = claude_flags,
                 idle_s: float = IDLE_S, stall_s: float = STALL_S, context_tokens: int = CONTEXT_TOKENS) -> None:
        """``exe()`` finds Claude Code (walkie.config.Config.claude_exe); ``flags(exe)`` says which of the optional
        flags it has (walkie.config.claude_flags). ``voice()`` opens the voice's socket for one answer
        (walkie.tts.ElevenVoice.stream), None — the words are only gathered. ``clean`` makes the model's words fit
        to be said (walkie.brain.for_speech)."""
        self.name = f"claude-{model}"
        self._workdir, self._exe, self._model, self._effort, self._popen = Path(workdir), exe, model, effort, popen
        self._voice, self._clean, self._flags = voice, clean, flags
        self._idle_s, self._stall_s, self._context_tokens = idle_s, stall_s, context_tokens
        self._lock = threading.Lock()  # the session: one call at a time starts, writes, replaces it
        self._session: _Session | None = None
        self._prompt: str | None = None
        self._hearing = threading.Lock()
        self._unheard: list[tuple[str, str]] = []  # (role, text) since its last message
        self._asked: set[str] = set()  # your phrases it was given since it started
        self._last_speech: Speech | None = None
        self._cuts = 0
        self.limited = False  # the subscription's limit refuses it now (walkie.brain says so in words)

    # --- what the brain asks of it ---

    def prepare(self, system: str) -> None:
        """The prompt it will think with (known ahead, so ``warm`` can start it before the first phrase)."""
        with self._lock:
            self._prompt = system

    def warm(self) -> None:
        """Starts the session now, so its start-up is over by the time you stop talking."""
        with self._lock:
            if self._prompt is not None:
                self._ready(self._prompt)

    def use(self, model: str) -> bool:
        """Thinks on ``model`` from now on («think on Sonnet», 0.3.0): the session on the old one is let go and one on
        ``model`` started at once — it is told the talk so far. False — it thinks on it already."""
        with self._lock:
            if model == self._model:
                return False
            self._model, self.name = model, f"claude-{model}"
            session, self._session = self._session, None
        if session is not None:
            self._end(session)
        threading.Thread(target=self.warm, name="live-warm", daemon=True).start()
        return True

    def close(self) -> None:
        """Lets the session go and waits for its Claude Code to exit, killing one that stays: walkie stops right
        after, and a thread left to wait for it would stop with walkie."""
        with self._lock:
            session, self._session = self._session, None
        if session is not None:
            self._end(session, wait=True)

    def hear(self, role: str, text: str) -> None:
        """Something of the talk it has not seen (walkie.brain.remember): told with its next message. Your phrase it
        was given, and its own words said as it wrote them, are not told back."""
        text = (text or "").strip()
        if not text:
            return
        with self._hearing:
            if role == "user" and text.removeprefix("The user:").strip() in self._asked:
                return
            last = self._last_speech
            if role == "model" and last is not None and last.done and text == last.text(timeout=0).strip():
                return
            self._unheard = (self._unheard + [(role, text)])[-HEARD_KEPT:]

    def forget(self) -> None:
        """What it has just read (a session's messages) must not stay with it: «after a reading only words are taken»
        holds for one phrase, and a session that keeps its talk would carry that text into the next ones, where
        actions are taken again. It is let go — once its answer is over — and a fresh one started at once: that one
        is told the talk, not what was read. A phrase that comes before its answer is over goes to a fresh one too."""
        with self._lock:
            session = self._session
            if session is None:
                return
            with session.lock:
                if session.turns:
                    session.retire = True  # at its result (``_on``)
                    return
            self._session = None
        self._end(session)
        threading.Thread(target=self.warm, name="live-warm", daemon=True).start()

    def call(self, system: str, turns: list[tuple[str, str]], tools: list[Tool], timeout: float,
             message: str | None = None, question: str | None = None) -> Reply | None:
        """``turns`` — the talk with the new message last (what a fresh session is told); ``message`` — what is new
        for a session that heard the talk (after a reading: only what was read); ``question`` — your words.
        ``timeout`` is for the answer's first sign: words come back at once, still being written; a JSON is waited
        for while it keeps coming (WRITE_S at most)."""
        deadline = time.monotonic() + timeout
        with self._lock:
            self._prompt = system
            session = self._ready(system)
            if session is not None and session.retire:  # it is to go once its answer is over (it has read what must
                self._cut_running(session)  # not stay, its talk has grown): you spoke before that — a fresh one
                self._session = None
                self._end(session)
                session = self._start(system)
            if session is None:
                return None
            self._cut_running(session)
            stream = self._open_voice()
            turn = _Turn(stream, deadline)
            text = self._message(session, turns, tools, message)
            with session.lock:
                session.turns.append(turn)
            if not self._write(session, {"type": "user", "message": {"role": "user", "content": text}}):
                self._kill(session)
                self._let_go(turn)
                return None
            session.fresh, session.used = False, time.monotonic()
            if question:
                with self._hearing:
                    self._asked.add(question.strip())
        if not turn.began.wait(max(0.0, deadline - time.monotonic())):
            log.warning("%s: no answer in %.1f s", self.name, timeout)
            self._stop(session, turn)
            self._let_go(turn)
            return None
        if turn.mode == "speech":
            return Reply(stream=turn.speech)
        while not turn.over.wait(WATCH_S):  # a decision being written: waited for while it keeps coming
            now = time.monotonic()
            if now - turn.last > self._stall_s or now - turn.started > WRITE_S:
                log.warning("%s: its decision stopped coming after %.1f s", self.name, now - turn.started)
                self._stop(session, turn)
                return None
        return self._actions(turn)

    # --- the session ---

    def _ready(self, system: str) -> _Session | None:
        """The running session for ``system``; a new one when there is none, it died or its prompt changed."""
        session = self._session
        if session is not None and (not session.alive or session.prompt != system
                                    or session.process.poll() is not None):
            self._session = None
            self._end(session)
            session = None
        return session if session is not None else self._start(system)

    def _start(self, system: str) -> _Session | None:
        exe = self._exe()
        if not exe:
            log.warning("%s: no Claude Code found", self.name)
            return None
        try:
            have = set(self._flags(exe))
        except Exception:  # noqa: BLE001 - the optional flags are left out; the session still has no hands
            log.exception("%s: the flags of %s could not be read", self.name, exe)
            have = set()
        if "--safe-mode" not in have:
            log.warning("%s: %s has no --safe-mode: your own CLAUDE.md and memory go into walkie's brain. Update "
                        "Claude Code.", self.name, exe)
        self._workdir.mkdir(parents=True, exist_ok=True)  # an empty folder: no project CLAUDE.md is read
        prompt = self._workdir / "system.txt"
        _put(prompt, system)
        command = [exe, "-p", "--model", self._model]
        if self._effort and "--effort" in have:
            command += ["--effort", self._effort]
        command += ["--system-prompt-file", str(prompt), *ALONE,
                    *(flag for flag in ("--safe-mode", "--disable-slash-commands") if flag in have),
                    "--input-format", "stream-json", "--output-format", "stream-json", "--include-partial-messages",
                    "--verbose"]
        errors = self._errors()
        try:
            process = self._popen(command, cwd=self._workdir, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=errors, text=True, encoding="utf-8", errors="replace", env=own_run_env(),
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as error:
            log.warning("%s: did not start: %s", self.name, error)
            return None
        finally:
            errors.close()  # the process keeps its own handle
        session = _Session(process, system)
        self._session = session
        with self._hearing:  # a fresh session is told the talk whole: nothing is owed to it
            self._unheard, self._asked, self._last_speech = [], set(), None
        threading.Thread(target=self._read, args=(session,), name="live-read", daemon=True).start()
        threading.Thread(target=self._watch, args=(session,), name="live-watch", daemon=True).start()
        log.info("%s: a live session started", self.name)
        return session

    def _errors(self):
        path = self._workdir / "stderr.log"
        try:
            fresh = not path.exists() or path.stat().st_size > STDERR_BYTES
        except OSError:
            fresh = True
        return open(str(path), "wb" if fresh else "ab")

    def _open_voice(self):
        if self._voice is None:
            return None
        try:
            return self._voice()
        except Exception:  # noqa: BLE001 - no socket: the words are gathered and said the plain way
            log.exception("%s: the voice's socket was not opened", self.name)
            return None

    def _message(self, session: _Session, turns: list[tuple[str, str]], tools: list[Tool],
                 message: str | None) -> str:
        parts = []
        with self._hearing:  # taken and emptied at once: what is heard meanwhile goes with the next message
            unheard, self._unheard = list(self._unheard), []
        if session.fresh:  # the talk whole: what it had not heard is in it
            said = [_said(role, text, "You") for role, text in turns[:-1]]
            if said:
                parts.append("The talk so far:\n" + "\n".join(said))
        elif unheard:
            parts.append("Since your last answer:\n" + "\n".join(_said(role, text, "walkie") for role, text in unheard))
        parts.append("Tools now: " + ", ".join(tool.name for tool in tools))
        last = turns[-1][1] if turns else ""
        parts.append(last if session.fresh or message is None else message)
        return "\n\n".join(part for part in parts if part)

    def _write(self, session: _Session, payload: dict) -> bool:
        try:
            with session.writing:
                session.process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
                session.process.stdin.flush()
            return True
        except (OSError, ValueError) as error:
            log.warning("%s: %s", self.name, error)
            return False

    def _cut_running(self, session: _Session) -> None:
        """A turn still being answered (a cut answer the model was still writing) is interrupted: the next phrase is
        not to wait behind it."""
        with session.lock:
            running = [turn for turn in session.turns if not turn.over.is_set()]
        if running:
            for turn in running:
                turn.cut_at = turn.cut_at or time.monotonic()
            self._interrupt(session)

    def _interrupt(self, session: _Session) -> None:
        self._cuts += 1
        if not self._write(session, {"type": "control_request", "request_id": f"cut-{self._cuts}",
                                     "request": {"subtype": "interrupt"}}):
            self._kill(session)

    def _stop(self, session: _Session, turn: _Turn) -> None:
        """A turn too slow: interrupted; killed with its process if even that does not end it."""
        turn.cut_at = turn.cut_at or time.monotonic()
        self._interrupt(session)
        if not turn.over.wait(STOP_WAIT_S):
            log.warning("%s: an interrupted turn did not end: the process is killed", self.name)
            self._kill(session)

    def _let_go(self, turn: _Turn) -> None:
        if turn.stream is not None:
            try:
                turn.stream.close()
            except Exception:  # noqa: BLE001
                log.exception("%s: the voice's socket did not close", self.name)
            turn.stream = None

    def _kill(self, session: _Session) -> None:
        session.alive = False
        try:
            session.process.kill()
        except Exception:  # noqa: BLE001 - whatever state it is in, it must not stay
            log.exception("%s: could not kill the process", self.name)

    def _end(self, session: _Session, wait: bool = False) -> None:
        """Lets the session go: its input ends and Claude Code exits by itself; killed if it has not in END_WAIT_S —
        waited for here when ``wait``, else in a thread of its own."""
        session.alive = False
        try:
            session.process.stdin.close()
        except Exception:  # noqa: BLE001
            pass

        def ended() -> None:
            try:
                session.process.wait(timeout=END_WAIT_S)
            except Exception:  # noqa: BLE001 - it must not stay
                self._kill(session)
        if wait:
            ended()
        else:
            threading.Thread(target=ended, name="live-end", daemon=True).start()

    # --- its answers ---

    def _read(self, session: _Session) -> None:
        """The session's lines, one by one, for as long as it lives. No line may end this thread — with it dead no
        turn would ever end — and whatever ends it, the turns still open are ended with it."""
        try:
            while True:
                try:
                    line = session.process.stdout.readline()
                except Exception:  # noqa: BLE001 - a broken pipe is its end
                    line = ""
                if not line:
                    break
                try:
                    event = json.loads(line)
                    if isinstance(event, dict):
                        self._on(session, event)
                except Exception as error:  # noqa: BLE001 - a line that is no JSON, or one no handler expects
                    if not isinstance(error, ValueError):
                        log.exception("%s: a line of the session could not be handled", self.name)
        finally:
            session.alive = False
            with session.lock:
                pending, session.turns = list(session.turns), collections.deque()
            for turn in pending:  # the process ended under them: no answer
                self._finish(turn, None)
            if pending:
                log.warning("%s: the session ended in the middle of an answer: %s", self.name, self._why())

    def _on(self, session: _Session, event: dict) -> None:
        kind = event.get("type")
        if kind == "rate_limit_event":  # the plan's limits as Claude Code tells them: «rejected» — the limit that
            info = event.get("rate_limit_info")  # holds now is reached, requests are refused until it resets
            if isinstance(info, dict) and info.get("status"):
                self.limited = info.get("status") == "rejected"
        with session.lock:
            turn = session.turns[0] if session.turns else None
        if turn is None:
            return
        turn.last = time.monotonic()
        if kind == "stream_event":
            inner = event.get("event")
            delta = inner.get("delta") if isinstance(inner, dict) else None
            if isinstance(delta, dict) and delta.get("type") == "text_delta":
                self._words(turn, str(delta.get("text") or ""))
        elif kind == "result":
            with session.lock:
                if session.turns and session.turns[0] is turn:
                    session.turns.popleft()
            session.used = time.monotonic()
            self._finish(turn, event)
            usage = event.get("usage") if isinstance(event.get("usage"), dict) else {}
            grown = sum(int(usage.get(key) or 0) for key in ("input_tokens", "cache_read_input_tokens",
                                                             "cache_creation_input_tokens", "output_tokens"))
            if session.alive and (session.retire or grown > self._context_tokens):
                if grown > self._context_tokens:
                    log.info("%s: the session's talk has grown to %s tokens: a fresh one", self.name, grown)
                self._retire(session)

    def _words(self, turn: _Turn, text: str) -> None:
        turn.raw += text
        if turn.mode is None:
            head = "".join(turn.raw.split())[:8]  # its first signs, whatever spaces stand between them
            if not head or head == "[" or (head.startswith("`") and len(head) < 3):
                return  # not told apart yet: «[{» is a JSON, «[deadpan]» a voice's tag before words
            if head.startswith(("{", "```", "[{")):
                turn.mode = "json"
                self._let_go(turn)
            else:
                turn.mode = "speech"
                turn.speech = Speech(stream=turn.stream, clean=self._clean)
                with self._hearing:
                    self._last_speech = turn.speech
                turn.speech.add(turn.raw)
            turn.began.set()
        elif turn.mode == "speech":
            turn.speech.add(text)

    def _finish(self, turn: _Turn, result: dict | None) -> None:
        """The turn is over — by its result, or (None) with its process. Whatever fails here, whoever waits for the
        turn is let go."""
        turn.result = result
        try:
            if turn.mode is None and not turn.raw.strip() and result is not None and not result.get("is_error"):
                whole = str(result.get("result") or "")
                if whole.strip():  # no pieces of it came (a Claude Code that sends none): the answer whole
                    self._words(turn, whole)
            if turn.mode == "speech":
                turn.speech.end(failed=result is None or bool(result.get("is_error")))
                if turn.speech.unsaid:
                    log.warning("%s: after its words the model wrote what is not said: %r", self.name,
                                turn.speech.unsaid[:200])
            else:
                self._let_go(turn)
        except Exception:  # noqa: BLE001
            log.exception("%s: a turn did not end cleanly", self.name)
        finally:
            turn.began.set()
            turn.over.set()

    def _actions(self, turn: _Turn) -> Reply | None:
        result = turn.result
        if result is None or result.get("is_error"):
            log.warning("%s: %s", self.name, str((result or {}).get("result") or (result or {}).get("subtype")
                                                  or self._why() or "ended without an answer")[:200])
            return None
        if turn.mode is None:
            log.warning("%s: an empty answer", self.name)
            return None
        calls = actions_of(turn.raw)
        if calls is None:
            log.warning("%s: not a decision: %r", self.name, turn.raw[:200])
            return None
        return Reply(calls=calls or [("reply", {"text": ""})])

    def _watch(self, session: _Session) -> None:
        """Words that stopped coming are interrupted; an interrupted turn that does not end is killed with its
        process; an idle session is let go. The watch itself must outlive whatever it stumbles on."""
        while session.alive:
            time.sleep(WATCH_S)
            try:
                if self._watched(session):
                    return
            except Exception:  # noqa: BLE001
                log.exception("%s: the session's watch stumbled", self.name)

    def _watched(self, session: _Session) -> bool:
        """One look at the session; True — it is gone (killed or let go). The watch writes nothing itself: a Claude
        Code that does not read its input would hold it on the write, and the watch is what kills such a one."""
        now = time.monotonic()
        with session.lock:
            head = session.turns[0] if session.turns else None
        if head is None:
            return now - session.used > self._idle_s and self._let_go_idle(session)
        if head.over.is_set():
            return False
        if head.cut_at is not None:
            if now - head.cut_at > STOP_WAIT_S:
                log.warning("%s: an interrupted turn did not end: the process is killed", self.name)
                self._kill(session)
                return True
        elif not head.began.is_set():
            if head.deadline is not None and now > head.deadline + STOP_WAIT_S:  # past its deadline and not even
                log.warning("%s: its message did not go in: the process is killed", self.name)  # interrupted: the
                self._kill(session)  # message is still being written, into a Claude Code that does not read it
                return True
        elif head.mode == "speech" and now - head.last > self._stall_s:
            log.warning("%s: its words stopped for %.0f s: the turn is interrupted", self.name, self._stall_s)
            head.cut_at = now
            threading.Thread(target=self._interrupt, args=(session,), name="live-cut", daemon=True).start()
        return False

    def _let_go_idle(self, session: _Session) -> bool:
        """An idle session is let go — if, with the lock held, it is idle still: a phrase may have come this very
        moment, and a session closed under it would cost that phrase."""
        with self._lock:
            with session.lock:
                busy = bool(session.turns)
            if busy or time.monotonic() - session.used <= self._idle_s:
                return False
            if self._session is session:
                self._session = None
        log.info("%s: no phrase for %.0f s: the session is let go", self.name, self._idle_s)
        self._end(session)
        return True

    def _retire(self, session: _Session) -> None:
        """Its talk has grown too long, or it has read what must not stay with it: let go, and a fresh one started
        at once for the next phrase. A phrase that has come meanwhile is answered first."""
        with self._lock:
            with session.lock:
                if session.turns:
                    session.retire = True
                    return
            if self._session is session:
                self._session = None
        self._end(session)
        threading.Thread(target=self.warm, name="live-warm", daemon=True).start()

    def _why(self) -> str:
        try:
            return (self._workdir / "stderr.log").read_bytes()[-300:].decode("utf-8", "replace").strip()
        except OSError:
            return ""


def actions_of(raw: str) -> list[tuple[str, dict]] | None:
    """The actions of a JSON answer — ``{"actions": [{"tool": …}]}``, one action alone, a list of them, in a code fence
    or not; what follows the JSON is not taken; words beside the actions (``say``) are a reply. None — no JSON to be
    read."""
    text = FENCE.sub("", raw.strip())
    starts = [at for at in (text.find("{"), text.find("[")) if at >= 0]
    if not starts:
        return None
    try:
        value, end = json.JSONDecoder().raw_decode(text, min(starts))
    except ValueError:
        return None
    if text[end:].strip():
        log.warning("after its JSON the model wrote %r: not taken", text[end:].strip()[:120])
    if isinstance(value, dict) and "actions" in value:
        items = value.get("actions")
    elif isinstance(value, dict) and value.get("tool"):
        items = [value]
    elif isinstance(value, list):
        items = value
    elif isinstance(value, dict) and "say" in value:
        items = []
    else:
        return None
    if not isinstance(items, list):
        return None
    calls = [(str(item.get("tool")), {key: v for key, v in item.items() if key != "tool"})
             for item in items if isinstance(item, dict) and item.get("tool")]
    say = str(value.get("say") or "").strip() if isinstance(value, dict) else ""
    if say and not any(name == "reply" for name, _ in calls):
        calls.append(("reply", {"text": say}))
    return calls


def _said(role: str, text: str, model: str) -> str:
    """A line of the talk: yours as «The user: …», the other side's under ``model`` — «You» in the talk a fresh
    session is told (its own answers), «walkie» in what happened since its last answer (what walkie really said)."""
    if role == "user":
        return text if text.startswith("The user: ") else f"The user: {text}"
    return f"{model}: {text}"


def _put(path: Path, text: str) -> None:
    """Makes ``path`` say ``text`` without ever leaving it empty or half-written for a reader (a Claude Code starting
    a moment earlier would think with no prompt at all). Nothing is written while the file says the same; otherwise it
    is written beside and put in place whole. Bytes, not text: on Windows text mode would turn each line's end into
    CRLF."""
    data = text.encode("utf-8")
    try:
        if path.read_bytes() == data:
            return
    except OSError:
        pass
    beside = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    beside.write_bytes(data)
    try:
        os.replace(beside, path)
    except OSError:  # Windows: a Claude Code that is ending holds the old one open right now — written in place
        path.write_bytes(data)
        try:
            beside.unlink()
        except OSError:
            log.warning("%s was left beside the prompt", beside.name)
