"""The hands: what the brain decided, done — and what came of it, in words to say.

* Claude Code: tasks, stops and slash commands go through the plugin inside the session (``link.send``); the
  plugin puts a task in as your own prompt and answers whether it started. Nothing is typed.
* VS Code: tabs are shown, closed sessions and Codex threads are opened through the bridge (``link.bridge``); the tab
  you named is closed, pinned or unpinned, a file walkie found is opened, all files saved (0.3.0, the radio's).
* Codex: its chat box takes no text from outside, so the bridge opens Codex's side bar and the keyboard types
  (Windows; ``keyboard.py``) — your words, a new thread's task (the bridge's ``codex_new`` first) and Codex's own
  commands /goal, /compact, /plan, /status (0.3.0).

Every outcome is said as it is: «Sent», or why not. Nothing is claimed that did not happen.
"""
from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable

from walkie.brain import Action
from walkie.link import OFF_BRIDGE, OFF_LINK, Link
from walkie.sessions import Session

NO_TURN = "no turn is running"  # the plugin's answer to a stop when its session is idle

log = logging.getLogger("walkie")

NEW_SESSION_S = 20.0  # a new tab's plugin says hello within this
SENT_AGAIN_S = 120.0  # the same text to the same session this soon is not sent again unless asked (the radio, 30.11)
WORDS = re.compile(r"\w+")
NO_PLUGIN = "{name} isn't on the link — is the walkie-link plugin installed in Claude Code?"
NO_BRIDGE = "the VS Code bridge isn't connected — is the walkie-bridge extension installed?"
TAB_SAID = {"close": "Closed", "pin": "Pinned", "unpin": "Unpinned"}


class Hands:
    def __init__(self, link: Link, watchers, keyboard=None, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep, errands=None) -> None:
        """``errands`` — where what went into each session is kept two days (walkie.errands)."""
        self._link, self._watchers, self._keyboard = link, watchers, keyboard
        self._clock, self._sleep = clock, sleep
        self.errands = errands
        self.sent: dict[str, tuple[str, float]] = {}  # each session's last text that went in, and when

    def sent_lately(self, action: Action) -> bool:
        """Whether this very text went into this session a moment ago (case and punctuation aside)."""
        last = self.sent.get(action.session)
        return (last is not None and self._clock() - last[1] <= SENT_AGAIN_S
                and WORDS.findall(last[0].lower()) == WORDS.findall(action.text.lower()))

    @property
    def types_into_codex(self) -> bool:
        return self._keyboard is not None

    def do(self, action: Action, sessions: list[Session]) -> str:
        """Does one action; returns what to say about it ("" when there is nothing to add)."""
        session = next((s for s in sessions if s.id == action.session), None)
        try:
            if action.kind == "send":
                return self.send(action, session)
            if action.kind == "type":
                return self.type(action, session)
            if action.kind == "show":
                return self.show(action, session)
            if action.kind == "stop":
                done, detail = self._link.send(action.session, "abort")
                return f"Stopped {called_name(action.name)}." if done else _why(action.name, detail, stop=True)
            if action.kind == "command":  # a busy session's plugin holds it till the turn is over: said so
                done, detail = self._link.send(action.session, "command", action.text, action.args)
                if not done:
                    return _why(action.name, detail)
                return (f"{called_name(action.name)} is busy — /{action.text} runs when its turn is over."
                        if detail == "queued" else f"Ran /{action.text} in {called_name(action.name)}.")
            if action.kind == "new":
                return self.new(action.text, sessions, model=action.model, effort=action.effort)
            if action.kind == "codex_new":
                return self.codex_new(action.text)
            if action.kind == "codex_command":
                return self.codex_command(action.text, action.args)
            if action.kind in TAB_SAID:
                return self.tab(action.kind, action.name)
            if action.kind == "save":
                done, detail, _ = self._link.bridge("save_all")
                return "Saved all files." if done else _bridge_why(detail)
            if action.kind == "open":  # a path walkie found itself (walkie.lookup), never one a model wrote
                done, detail, _ = self._link.bridge("open_file", {"path": action.text})
                return f"Opened {action.name}." if done else _bridge_why(detail)
        except Exception:  # noqa: BLE001 - one broken action must not take the radio down; it is said
            log.exception("the action %s failed", action.kind)
            return f"That didn't work: {action.kind} {action.name} failed."
        return ""

    def send(self, action: Action, session: Session | None) -> str:
        if session is not None and session.kind == "codex":
            said = self._to_codex(action.text)
            if said == "Sent to Codex." and self.errands is not None:
                self.errands.add(action.session, action.text)
            return said
        done, detail = self._link.send(action.session, "task", action.text)
        if done:
            self.sent[action.session] = (action.text, self._clock())
            if self.errands is not None:
                self.errands.add(action.session, action.text)
            return (f"Sent to {called_name(action.name)}." if detail != "queued"
                    else f"Queued for {called_name(action.name)}, after its turn.")
        return _why(action.name, detail)

    def type(self, action: Action, session: Session | None) -> str:
        """Your words put into a session's prompt box and left there for you to send (0.3.0, the radio's type): the
        plugin fills the box of a Claude Code session (after what you had typed in it); Codex's is typed into."""
        typed = f"Typed into {called_name(action.name)} — send it when you're ready."
        if session is not None and session.kind == "codex":
            said = self._to_codex(action.text, send=False)
            return typed if said == "Sent to Codex." else said
        done, detail = self._link.send(action.session, "fill", action.text)
        return typed if done else _why(action.name, detail)

    def show(self, action: Action, session: Session | None) -> str:
        if action.text == "codex-thread":
            done, detail, _ = self._link.bridge("codex_open", {"thread": action.session})
            if done:
                self._watchers.select(action.session)
                return ""
            return _bridge_why(detail)
        if action.text == "codex":
            done, detail, _ = self._link.bridge("codex_sidebar")
            return "" if done else _bridge_why(detail)
        label = tab_for(session.title if session else action.name, self._link.tabs())
        if label is not None:
            done, detail, _ = self._link.bridge("show", {"label": label})
            if done:
                self._link.bridge("claude_last")
                return ""
        done, detail, _ = self._link.bridge("claude_open", {"session": action.session})
        return "" if done else _bridge_why(detail)

    def new(self, text: str, sessions: list[Session] = (), *, model: str = "", effort: str = "") -> str:
        """A new Claude Code tab — its model and thinking set first when you named them (the radio's way), then the
        task given to it — only to a session that is new on the link and has no transcript yet: an old tab that merely
        reconnects in the meantime must not get it."""
        before = set(self._link.sessions())
        known = {s.id for s in sessions}
        done, detail, _ = self._link.bridge("claude_new")
        if not done:
            return _bridge_why(detail)
        if not (text or model or effort):
            return "Opened a new session."
        end = self._clock() + NEW_SESSION_S
        while self._clock() < end:
            fresh = [s for s in self._link.sessions() if s not in before and s not in known]
            if fresh:
                for kind, value in (("model", model), ("effort", effort)):
                    if value:
                        self._link.send(fresh[0], "command", kind, value)
                on = ", ".join([*([f"on {model.capitalize()}"] if model else []),
                                *([f"{effort} thinking"] if effort else [])])
                if not text:
                    return f"Opened a new session {on}."
                sent, detail = self._link.send(fresh[0], "task", text)
                return (f"Started a new session{' ' + on if on else ''}, with that." if on
                        else "Started a new session with that.") if sent else _why("the new session", detail)
            self._sleep(0.5)
        return "I opened a new tab, but its plugin didn't check in, so the task wasn't sent."

    def codex_new(self, text: str) -> str:
        """A new thread in Codex — its own «new chat», through the bridge — and its task typed in as a message is
        (0.3.0, the radio's codex_new)."""
        done, detail, _ = self._link.bridge("codex_new")
        if not done:
            return _bridge_why(detail)
        if not text:
            return "Opened a new Codex session."
        if self._keyboard is None:
            return "Opened a new Codex session, but I can't type the task into it on this system."
        said = self._to_codex(text)
        return "Started a new Codex session with that." if said == "Sent to Codex." else said

    def codex_command(self, command: str, args: str = "") -> str:
        """One of Codex's own commands — /goal, /compact, /plan, /status — typed into its chat box (0.3.0, the radio's
        way). What it did shows in Codex's panel: walkie says it typed it, not that it was done."""
        said = self._to_codex(f"/{command} {args}".strip())
        return f"Typed /{command} into Codex." if said == "Sent to Codex." else said

    def tab(self, kind: str, label: str) -> str:
        """The tab you named closed, pinned or unpinned (0.3.0, the radio's) — or why not."""
        done, detail, _ = self._link.bridge(kind, {"label": label})
        if not done:
            return _bridge_why(detail)
        if detail == "already pinned":
            return f"{label} is already pinned."
        if detail == "not pinned":
            return f"{label} isn't pinned."
        return f"{TAB_SAID[kind]} {label}."

    def _to_codex(self, text: str, send: bool = True) -> str:
        if self._keyboard is None:
            return "I can't type into Codex on this system yet."
        waiting = self._keyboard.ready()
        if waiting:
            return waiting
        done, detail, _ = self._link.bridge("codex_sidebar")
        if not done:
            return _bridge_why(detail)
        self._sleep(1.0)  # the side bar takes the keyboard
        # a keyboard of your own (README, «Hack it») may know no ``send``: a send calls it as it always did
        failed = self._keyboard.type_and_send(text) if send else self._keyboard.type_and_send(text, send=False)
        return f"Codex: {failed}." if failed else "Sent to Codex."


def tab_for(title: str, tabs: list[dict]) -> str | None:
    """The label of the one Claude Code tab showing ``title``. VS Code cuts long labels («Fix the login bug in…»)."""
    title = " ".join(title.split())
    found = []
    for tab in tabs:
        if tab.get("kind") != "claude":
            continue
        label = str(tab.get("label") or "")
        bare = label[:-1].rstrip() if label.endswith("…") else label
        if label == title or (label.endswith("…") and bare and title.startswith(bare)):
            found.append(label)
    return found[0] if len(found) == 1 else None


def called_name(name: str) -> str:
    """A session's name as said in a sentence: a long one — a prompt it was named by — in quotes, so «Stopped “Write
    the release notes for this week”.» reads as a name, not as an order."""
    return f"“{name}”" if len(name.split()) > 3 else name


def _why(name: str, detail: str, stop: bool = False) -> str:
    if detail == OFF_LINK:
        return NO_PLUGIN.format(name=name)
    if stop and detail == NO_TURN:
        return f"{name} isn't running anything."
    return f"{name}: {detail}."


def _bridge_why(detail: str) -> str:
    return NO_BRIDGE[0].upper() + NO_BRIDGE[1:] if detail == OFF_BRIDGE else f"VS Code: {detail}."
