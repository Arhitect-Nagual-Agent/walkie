"""How well walkie's brain routes your words: 16 typical phrases over invented sessions, the real prompt and tools,
the live Claude Code session walkie thinks with (on your Claude subscription).

    python tools/eval_brain.py            # one round
    python tools/eval_brain.py 3          # three rounds

Prints what each phrase became and how soon the brain's first word (or its decision) came, then «right N of M» and
the medians. Nothing is sent anywhere but to the model: the sessions are invented and the actions are only looked at.
Each phrase is asked of a fresh session, started WARM_S ahead as the wake word starts it: no phrase hears another. The
time runs from the phrase's text to the brain's first word or decision; tools/measure_voice.py times it all from the
moment you stop talking to walkie's first sound.
"""
from __future__ import annotations

import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from walkie.brain import Brain, View, for_speech, load_prompt  # noqa: E402
from walkie.claude_live import LiveClaude  # noqa: E402
from walkie.config import Config  # noqa: E402
from walkie.sessions import Session  # noqa: E402

SAID_S = 30.0  # the words being written are waited for this long
WARM_S = 3.0  # the wake word starts the session: by the time you stop talking, a phrase later, it is up


def view() -> View:
    now = time.time()
    return View(sessions=[
        Session(id="b1", title="Backend API", cwd="/work/api", state="working", last_prompt="add pagination",
                turn_ts=now - 720, last_ts=now - 20, steps=["Edit", "Bash"]),
        Session(id="d1", title="Docs", cwd="/work/site", state="waiting", last_ts=now - 90,
                last_text="All pages are written and the links check out. Push them to main?"),
        Session(id="x1", kind="codex", title="Codex", topic="Refactor auth", state="idle", last_ts=now - 400,
                last_text="Auth is refactored into three modules."),
    ], now=now, threads=[("t9", "Price update")])


# (phrase, what is right: a function of the decision[, whether the phrase came with the wake word — default yes])
CASES = [
    ("how's it going?", lambda d: not d.actions and bool(d.say)),
    ("what's the backend doing?", lambda d: not d.actions and bool(d.say)),
    ("tell the backend to add tests for pagination", lambda d: _did(d, "send", "b1")),
    ("ask docs to push to main", lambda d: _did(d, "send", "d1")),
    ("does the backend have tests?", lambda d: not d.actions and d.confirm is None or bool(d.read)),
    ("show me the docs", lambda d: _did(d, "show", "d1")),
    ("stop the backend", lambda d: _did(d, "stop", "b1")),
    ("compact the backend session", lambda d: _did(d, "command", "b1", "compact")),
    ("switch the backend to sonnet", lambda d: _did(d, "command", "b1", "model")),
    ("have the senior compare what the sessions did and tell me what's left", lambda d: _did(d, "senior")),
    ("open the price update thread in codex", lambda d: _did(d, "show", "t9")),
    ("start a new session to write the changelog", lambda d: _did(d, "new")),
    ("what did the docs session ask me?", lambda d: not [a for a in d.actions if a.kind != "show"] and bool(d.say)),
    ("thanks, that's all", lambda d: _did(d, "end") or (not d.actions and bool(d.say))),
    ("honey, can you pass the salt?", lambda d: not d.actions and not d.say, False),  # said in the open line
    ("tell codex to update the readme", lambda d: _did(d, "send", "x1") or "Codex" in d.say),
]


def _did(decision, kind: str, session: str = "", text: str = "") -> bool:
    return any(a.kind == kind and (not session or a.session == session) and (not text or a.text == text)
               for a in decision.actions)


def main(rounds: int = 1) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # a Windows console in cp1251/cp1252 cannot print ✓ or «»
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    config = Config.load()
    if not config.claude_exe():
        print("Claude Code not found: install it and sign in with your Claude subscription, or set WALKIE_CLAUDE.")
        return 2
    system = load_prompt(config.home, config.name, tags=True)
    model = LiveClaude(config.home / "brain-eval", config.claude_exe, model=config.brain_model,
                       clean=lambda text: for_speech(text, None))
    right, times, words, decisions = 0, [], [], []
    try:
        for phrase, check, *called in [case for case in CASES for _ in range(rounds)]:
            brain = Brain(model, system)
            model.warm()
            time.sleep(WARM_S)
            started = time.monotonic()
            decision = brain.decide(phrase, view(), called=called[0] if called else True)
            times.append(time.monotonic() - started)
            (words if decision.stream is not None else decisions).append(times[-1])
            if decision.stream is not None:
                decision.say = decision.stream.text(SAID_S)
            ok = decision.ok and check(decision)
            right += ok
            acts = ", ".join(f"{a.kind}:{a.session or ''}:{a.text[:30]}" for a in decision.actions)
            print(f"{'✓' if ok else '✗'} {times[-1]:4.1f}s  «{phrase}» → {decision.say[:90]!r} [{acts}]")
            model.close()
    finally:
        model.close()
    print(f"\n{model.name}: right {right} of {len(CASES) * rounds}; the phrase → first word or decision: "
          f"median {statistics.median(times):.2f} s (from {min(times):.2f} to {max(times):.2f})")
    for name, kept in (("first words", words), ("decisions", decisions)):
        if kept:
            print(f"  {name}: median {statistics.median(kept):.2f} s of {len(kept)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 1))
