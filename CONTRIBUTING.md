# Contributing

walkie is small on purpose: each file does one thing and says why at its top. Keep it that way.

## Setup

```bash
git clone https://github.com/Arhitect-Nagual-Agent/walkie && cd walkie
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest            # no keys, no audio, no network: everything external is faked
ruff check .
```

The plugin's and the bridge's contract tests need `node` on PATH (they're skipped otherwise): they run the
JavaScript that signs requests and check it against Python, byte for byte.

The plugin itself is tested inside Claude Code, against a fake walkie that checks every signature (Claude Code
2.1.275 or newer):

```bash
claude plugin test plugin/walkie-link
```

## Rules of the house

- **A test first.** A bug fix starts with a test that fails for that bug. A feature starts with the test of what it
  does for the user.
- **Comments say why, not what.** If a constant exists because of something you measured, write what you measured.
- **Safety in code.** If the model must not do something, enforce it in `brain.Brain._decision` or `hands`, and test it
  with the everyday phrase that would wrongly pass ("did the tests pass?", "tell me…", "okay never mind"). A line in
  the prompt is a wish.
- **Say what happened.** Every action ends in a sentence the user hears: done, or why not. Never claim what didn't
  happen.
- **No secrets, no personal data** in code, tests, fixtures or logs. Tests use invented sessions.
- **Small files.** If a file grows past ~500 lines, it's probably doing two things (`sessions.py`, with its two
  watchers, is the one to split next).

## Common changes

| Change | Where | Test |
|---|---|---|
| a speech-to-text or voice provider | `stt.py` / `tts.py` + its `make_*` | a fake socket / HTTP transport |
| another brain | a `llm.Model` (see `claude_live.LiveClaude`), passed to `Brain` in `__main__.build` | a fake process, as in `tests/test_claude_live.py` |
| a tool for the brain | `brain.tools`, `brain.Brain._decision`, `prompts/rules.md`, `hands.Hands.do` | `tests/test_brain.py` |
| a bridge command | `extension.js` `RUN` (only what walkie sends) + `hands` | `tests/test_bridge_contract.py` |
| another agent's sessions | a watcher in `sessions.py` + `__main__.make_watchers` | `tests/test_sessions.py` |
| your language | in `brain`: `ASKS`, `TO_WALKIE`, `NEGATED`, `ASKED_ABOUT`, `REFERS`, `COMMON`, `JOINING`, `COMMANDS_ASKED`; in `radio`: `YES` / `CANCEL`, greetings in `without_name` — all of them, or "don't tell…" in your language would send | `tests/test_brain.py`, `tests/test_gates.py`, `tests/test_radio.py` |
| typing on macOS / Linux | `keyboard.py` | by hand, and say so in the PR |

## Measure it

A change that touches how soon walkie answers comes with numbers: `python tools/eval_brain.py` (16 commands against
the live brain on your Claude plan — how many right, and how soon) and `python tools/measure_voice.py` (end to end, from
the moment you stop talking to the first sound; it spends a little of your ElevenLabs quota).

## Pull requests

Describe what changes for someone talking to walkie, and how you checked it. If you couldn't check something live
(another OS, a provider you don't have), say that too.
