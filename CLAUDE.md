# walkie — notes for AI coding agents

A voice radio for coding agents: wake word → speech-to-text → a fast tool-calling brain → speech + actions on
Claude Code sessions (via a plugin), VS Code tabs (via an extension) and Codex (keyboard, Windows).

## Commands

- `pip install -e ".[dev]"`, then `pytest` (no keys, no audio, no network) and `ruff check .`
- `python -m walkie status` — the digest of the sessions on this machine (read-only, no keys)
- `python -m walkie doctor` — what is missing

## Map

`walkie/radio.py` (the loop) → `brain.py` (digest, tools, code-held safety rules; prompts in `prompts/`) →
`hands.py` (actions) → `link.py` (local server) ↔ `plugin/walkie-link/hooks/register.ts` (inside Claude Code) and
`vscode/walkie-bridge/extension.js` (inside VS Code). Eyes: `sessions.py`. Ears/voice: `wake.py`, `stt.py`,
`tts.py`, `audio.py`. Senior: `senior.py`. Setup: `install.py`, `__main__.py`. Details: `docs/ARCHITECTURE.md`.

## Rules

- Write the failing test first; keep every test free of real keys, audio devices and network.
- Never weaken a safety rule in `brain.Brain._decision` (send needs a send-word, read-then-only-reply, stop/command
  need their words, not negated or asked about; every word of a text must be the user's) without a test showing why.
- The plugin's and the bridge's signing must match `link.sign` byte for byte — `tests/test_plugin_contract.py`
  and `tests/test_bridge_contract.py` check it. Every request is signed and every answer proven; never add a path
  that skips it.
- Code that holds backslashes (regexes) is written with a file-writing tool, never through a shell heredoc.
- Don't add dependencies lightly; the core needs five.
- No personal data, keys or real transcripts anywhere in the repository.
