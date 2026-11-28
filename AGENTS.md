# AGENTS.md — install walkie for your user

You are a coding agent (Claude Code, Codex, or another) and your user asked you to set up walkie — a voice radio
that lets them talk to their Claude Code and Codex sessions. Follow these steps in order. Each step says how to
check it worked. Don't skip the checks, and don't claim a step worked without its check.

## 0. What the user needs to give you

Two keys. Ask for them; never invent, guess or reuse a key you found elsewhere on the machine.

- `ELEVENLABS_API_KEY` — https://elevenlabs.io/app/settings/api-keys (needs Speech to Text and Text to Speech).
  Only the API is used: no ElevenLabs agent.
- `GEMINI_API_KEY` — https://aistudio.google.com/apikey (the free tier works). Or, instead, an OpenAI-compatible
  endpoint: `WALKIE_LLM_URL`, `WALKIE_LLM_MODEL`, `WALKIE_LLM_KEY`.

If they'd rather not hand keys to you, they paste them into `~/.walkie/config.env` themselves after step 3.

## 1. Check the machine

| Check | Command | Need |
|---|---|---|
| Python | `python3 --version` (Windows: `py -3 --version`) | 3.10 or newer |
| git | `git --version` | any |
| PortAudio (Linux only) | `ldconfig -p \| grep libportaudio` | if missing: `sudo apt install libportaudio2` (ask the user before sudo) |
| Claude Code | `claude --version` | 2.1.275+ for the plugin (tested with 2.1.332); without it there's no passing words into sessions and no senior. walkie also finds the `claude` inside the VS Code extension; the senior refuses an npm `claude.cmd` — point `WALKIE_CLAUDE` at a native executable |
| VS Code CLI | `code --version` | optional; `walkie setup` uses it to install the tab bridge (it also looks where the installers put it); without it, install `~/.walkie/walkie-bridge-*.vsix` by hand, or tell the user: Command Palette → «Shell Command: Install 'code' command in PATH» |
| Codex | does `~/.codex` exist? | optional |

## 2. Get the code and install it

```bash
git clone https://github.com/Arhitect-Nagual-Agent/walkie ~/walkie
cd ~/walkie
python3 -m venv .venv
. .venv/bin/activate                    # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e .
walkie --version
```

Check: `walkie --version` prints a version. On Windows use `py -3 -m venv .venv` and `.venv\Scripts\python -m pip`.

## 3. Set it up

```bash
walkie setup
```

This downloads the wake-word models (checked against pinned SHA-256 sums), creates `~/.walkie/link.token`,
copies the Claude Code plugin to `~/.walkie/plugin/walkie-link` and names it in `~/.claude/settings.json`
(`env.CLAUDE_CODE_PLUGIN_DIRS`; a backup of the settings is written next to them), installs the VS Code extension
`walkie.walkie-bridge`, and writes `~/.walkie/config.env` from the annotated example if there is none.

Without Claude Code: `walkie setup --no-plugin`. Without VS Code: `walkie setup --no-bridge`.

## 4. Put the keys in

Write the two keys into `~/.walkie/config.env` (lines `ELEVENLABS_API_KEY=…` and `GEMINI_API_KEY=…`) with your
file-editing tool. Never put a key into a shell command (it lands in the history), never print it back, never
commit it. On macOS/Linux: `chmod 600 ~/.walkie/config.env`.

## 5. Verify

```bash
walkie doctor --json
```

Every check must have `"ok": true` except the optional ones (`"optional": true`: the VS Code bridge, Codex).
A broken setting comes back as one check named `Settings` with the setting's name in `detail`. Fix what isn't ok:

| Failing check | Fix |
|---|---|
| ElevenLabs key / Brain | step 4 |
| Wake-word models | rerun `walkie setup`; behind a proxy, download the three files listed in `walkie/wake.py` by hand into `~/.walkie/models` |
| Audio | `walkie devices`; set `WALKIE_MIC` / `WALKIE_SPEAKER` in `config.env` to part of a device name |
| Claude Code | set `WALKIE_CLAUDE` in `~/.walkie/config.env` to the native `claude` executable |
| Claude Code plugin | `walkie setup`; then restart the user's open Claude Code sessions (only new sessions load it) |
| VS Code bridge | `walkie setup`, or install `~/.walkie/walkie-bridge-*.vsix` from VS Code's Extensions view («Install from VSIX…») |
| Port <number> | taken: another walkie is running, or set `WALKIE_PORT` |

Then `walkie status` must print the user's sessions with a transcript from the last six hours (or «No live
sessions.» if there are none).

## 6. Hand over

Tell the user, in their language:

1. Restart the Claude Code sessions that were open before setup.
2. Put on a headset and run `~/walkie/.venv/bin/walkie run` (Windows: `~\walkie\.venv\Scripts\walkie run`) — the
   `walkie` command lives in that venv; or activate the venv first. Say «Hey Jarvis, how's it going?».
3. To make it theirs: `~/.walkie/persona.md` (start from `walkie/prompts/persona.md`) and `WALKIE_VOICE` (any
   ElevenLabs voice id). Everything else is in `~/.walkie/config.env`. On Windows, typing into Codex is opt-in:
   `WALKIE_CODEX_TYPING=1` — tell them walkie types into whatever has the focus inside VS Code after opening
   Codex's side bar, and let them decide.
4. To remove: `walkie setup --remove` (from the venv, as above), then delete `~/.walkie` and the clone.

Don't start `walkie run` yourself: it opens the microphone, and that's the user's call.
