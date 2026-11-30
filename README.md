# walkie

[![CI](https://github.com/Arhitect-Nagual-Agent/walkie/actions/workflows/ci.yml/badge.svg)](https://github.com/Arhitect-Nagual-Agent/walkie/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
![Built on Windows](https://img.shields.io/badge/built%20on-Windows%2011-0078D4)
![macOS and Linux](https://img.shields.io/badge/macOS%20%2F%20Linux-tests%20pass%2C%20not%20yet%20tried%20live-lightgrey)

**A walkie-talkie for your coding agents in VS Code.** Put on a headset and walk away from the keyboard: walkie tells
you when a Claude Code or Codex session is done or waiting for you, and puts your answer into that session. Made for
VS Code with Claude Code in its tabs and Codex in its side bar: walkie shows and opens the tabs and sessions there too
(your words reach Codex by typing: Windows, opt-in). Claude Code in a terminal works as well — without the tabs and
Codex.

> **Built on Windows.** walkie is made and used every day on Windows 11 with VS Code. On macOS and Linux the whole test
> suite passes in CI on every push, but nobody has run it there live yet. If you do, please
> [open an issue](https://github.com/Arhitect-Nagual-Agent/walkie/issues) — what worked and what didn't.

<p align="center">
  <a href="https://arhitect-nagual-agent.github.io/walkie/"><img src="docs/media/walkie.gif" width="800" alt="A live run in VS Code: «Hey Jarvis, how's it going?» — walkie sums up three Claude Code tabs and Codex in one breath: API asks whether to deploy, docs asks to push, web waits for permission to run its tests."></a>
</p>

<p align="center">
  <b><a href="https://arhitect-nagual-agent.github.io/walkie/">▶ Watch the video, with sound</a></b> (3½ min, every scenario)<br>
  <sub>Recorded live in VS Code: Claude Code tabs and Codex at work, walkie's real replies. The human voice is synthesized.</sub>
</p>

```text
You     Hey Jarvis, how's it going?
walkie  Backend's still on the migration, twelve minutes in. Docs is done and wants to know if it should push.
You     Tell docs to push.
walkie  Sent to Docs.
          …four minutes later, while you're making coffee…
walkie  Backend is waiting for you: deploy now?
You     Not yet. Ask the senior whether we need that new index at all.
walkie  I asked the senior. I'll tell you when it answers.
```

## Why

I run five or six Claude Code tabs and Codex at once. Claude Code already does the work — on my machine, on my
servers. What kept me at the keyboard wasn't the code; it was checking which tab was done and which one was waiting
for my "yes". Voice was the last thing tying me to the desk.

So I built a radio. I put on a headset, lie on the couch and ask "Hey Jarvis, how's it going?" It tells me who's
working, who's done and who's waiting, and puts my answer into the right tab. When a session finishes or asks
something, it says so on its own.

It answers to "Jarvis" because that's the wake word openWakeWord ships pretrained; the persona — dry, quick, a step
ahead, no "sir" — is a prompt, rewrite it. It's a weekend project grown out of the radio I use every day. Expect rough
edges; issues welcome.

## What it does

- **Hears you on your machine.** The wake word runs locally; audio goes to the cloud only while you talk to walkie.
- **Knows all your sessions.** It reads the transcripts Claude Code and Codex already write: who's working and for
  how long, what each one said last, which one asks you something. Nothing to set up per session.
- **Tells you what needs you.** "Docs is waiting for you: push them to main?" "Backend is done: all 42 tests pass."
  "API needs your permission to run a command." (Done is announced after turns of three minutes or more.)
- **Passes your words on.** "Tell the backend to add tests" lands in that session as your own prompt — through a small
  Claude Code plugin, not keystrokes; a busy session gets it after its current turn. If the text isn't your own
  words, walkie reads it back first.
- **Moves your editor.** Shows a session's tab, reopens one of the last five Claude Code sessions you closed in the
  past two days by name, opens one of your ten newest Codex threads — through a VS Code extension that uses VS Code's
  own API.
- **Stops, compacts, switches models.** "Stop the backend", "compact the docs session", "switch it to Sonnet".
- **Has a senior for real questions.** "Ask the senior what's left in the API project" goes to a long-lived Claude
  Code session (Opus, read-only) that reads the project and the sessions' transcripts, then reports back.

## How it's different

If you want to dictate into one agent, voice mode and dictation tools do it well. walkie is for when five agents
run at once and you want to know which one needs you.

| | voice input (dictation, voice mode) | walkie |
|---|---|---|
| Who talks first | you | you — and walkie, when a session finishes or waits for you |
| Which agents | the window in front of you | every Claude Code tab in VS Code + the Codex thread in its side bar (terminal Claude Code too) |
| How your words get in | typed or pasted into the focused box | a plugin inside each Claude Code session (Codex: typed, Windows, opt-in) |
| What you hear | your agent's reply, read out | one line per session: who works, who's done, who waits |
| Thinking | the agent you talk to | a fast model to talk, a read-only Claude Code session to think |

## What you need

| | What for | Notes |
|---|---|---|
| **ElevenLabs API key** | **Scribe** (speech-to-text, realtime) and **Eleven v4** (the voice). Just the API — no ElevenLabs agent, no Conversational AI. | Billed by ElevenLabs on your plan: recognition only while you talk to walkie, speech only for its replies. |
| **Gemini API key** | The fast brain ([why Gemini](#why-gemini-flash-lite-when-i-pay-for-claude-and-chatgpt)), or any OpenAI-compatible endpoint. | The free tier works, but fails now and then (add a spare brain) and Google may use free-tier prompts — your sessions' digest — to improve its products. Use a paid key or a local model if that matters. |
| **Claude Code** | The plugin that puts your words into sessions; the senior. | The `claude` CLI, found on PATH, at the native installer's place or inside the VS Code extension — or set `WALKIE_CLAUDE`. Tested with 2.1.332; the plugin uses Claude Code's hooks-module API, which is young. |
| **VS Code** | Where walkie lives: it shows tabs, opens new and closed sessions, reaches Codex. | Without it, Claude Code in a terminal still gets the news and your words — no tabs, no Codex. |
| **A headset** | Recommended. With speakers, set `WALKIE_BARGE_IN=0`. | |
| Python 3.10+ | | macOS ships 3.9: `brew install python@3.12`. |

**Your voice, your choice:** pick any voice in the [ElevenLabs Voice Library](https://elevenlabs.io/app/voice-library)
and put its id into `WALKIE_VOICE`.

**Platforms:** used live on Windows. macOS and Linux run the test suite in CI on every push to `main` and every pull
request, but haven't been used live yet — reports welcome.

## Quick start

**Let your agent do it.** Paste this into Claude Code or Codex:

```text
Install walkie for me from https://github.com/Arhitect-Nagual-Agent/walkie — follow its AGENTS.md.
```

**Or yourself, in two commands** (Python 3.10+, with [pipx](https://pipx.pypa.io) or [uv](https://docs.astral.sh/uv/)):

```bash
pipx install git+https://github.com/Arhitect-Nagual-Agent/walkie    # or: uv tool install git+https://github.com/Arhitect-Nagual-Agent/walkie
walkie setup      # wake-word models, the Claude Code plugin, the VS Code bridge — then it asks for your two keys
```

Linux: `sudo apt install libportaudio2` first. Then:

```bash
walkie doctor          # keys, audio, models, Claude Code, the plugin, the bridge (--json for agents)
walkie say "Hello"     # your voice and your speaker, in one go
walkie status          # what walkie sees in your sessions right now — no keys, no audio
walkie run             # "Hey Jarvis…"
```

To hack on it, from a clone: `git clone https://github.com/Arhitect-Nagual-Agent/walkie && cd walkie`, a venv,
`pip install -e ".[dev]"`, `pytest`. The keys live in `~/.walkie/config.env` (only you can read it); `walkie setup`
asks for the missing ones, or write them there yourself.

Sessions you open after `walkie setup` load the plugin; restart the ones already open. On macOS, allow the
microphone for your terminal app (System Settings → Privacy & Security → Microphone) — without it the mic is silent.

Prefer Claude Code's own plugin manager? `walkie setup --no-plugin`, then in a Claude Code session:

```text
/plugin install walkie-link --marketplace Arhitect-Nagual-Agent/walkie
```

## How it works

```text
 headset ─▶ ears    wake word (local) ─▶ Scribe realtime (only while you talk)
                                                │ your words
            eyes    transcripts ─▶ digest ─▶  brain    Gemini Flash-Lite, ~1.5 s, answers only with tools
                    ~/.claude/projects          │
                    ~/.codex/sessions           ▼
 headset ◀─ voice   Eleven v4 ◀─ what to say   hands ─ link on 127.0.0.1 ─┬─ plugin inside each Claude Code session
                                                │                         ├─ VS Code bridge: tabs, sessions, threads
                                                │                         └─ keyboard → Codex (Windows, opt-in)
            senior  Claude Code, Opus, read-only ◀─ questions that take thought
```

~4,000 lines of Python, a 300-line VS Code extension and a 300-line Claude Code plugin — one evening's read. Each
part is one file with one job:

| File | Job |
|---|---|
| [`walkie/radio.py`](walkie/radio.py) | the loop: wake → listen → think → speak + act → open line; news when idle |
| [`walkie/brain.py`](walkie/brain.py) | the digest, the tools, the decisions — and the checks held in code |
| [`walkie/prompts/`](walkie/prompts) | `persona.md` (who it is — yours to rewrite), `rules.md`, `tags.md` |
| [`walkie/sessions.py`](walkie/sessions.py) | the eyes: Claude Code and Codex transcripts → sessions and events |
| [`walkie/link.py`](walkie/link.py) | the local server the plugin and the bridge talk to, signed both ways |
| [`walkie/hands.py`](walkie/hands.py) | actions → plugin / bridge / keyboard, outcomes in plain words |
| [`walkie/senior.py`](walkie/senior.py) | the senior Claude Code session |
| [`walkie/llm.py`](walkie/llm.py) | Gemini and OpenAI-compatible models with forced tool calls |
| [`walkie/stt.py`](walkie/stt.py), [`tts.py`](walkie/tts.py), [`wake.py`](walkie/wake.py), [`audio.py`](walkie/audio.py) | ears and voice |
| [`walkie/keyboard.py`](walkie/keyboard.py) | typing into Codex, guarded |
| [`plugin/walkie-link`](plugin/walkie-link) | the Claude Code plugin (a hooks module) |
| [`vscode/walkie-bridge`](vscode/walkie-bridge) | the VS Code extension |

The details — threads, the conversation, the wire, the transcripts — are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Why it's built this way

**Two brains.** In a voice conversation a pause longer than two seconds feels broken. The brain you talk to is a small
fast model with tools; anything that takes thought goes to the senior, a Claude Code session allowed to take a minute.

### Why Gemini Flash-Lite when I pay for Claude and ChatGPT

My own voice commands (28 phrases in Russian, the real prompt and tools, November 2026):

| Brain | How it's called | Right | Median |
|---|---|---|---|
| **Gemini 3.5 Flash-Lite**, minimal thinking | API key | 27/28 | **1.4 s** |
| Claude Haiku 5.5 | `claude -p` on the subscription | 28/28 | 3.5 s |
| Claude Sonnet 5.5 | `claude -p` on the subscription | 26/28 | 5.8 s |

On a smaller set, Codex (`codex exec` on the ChatGPT subscription) got every phrase right in 7–15 s, and the free
OpenRouter and NVIDIA models 4–7 of 8 in 2.3–3.6 s. Haiku is as accurate and 2.5× slower — every call starts a
process — and Sonnet 4×; and a subscription's limits are the ones your coding sessions live on. So the subscriptions
do what they're best at: the senior is Claude Code on Opus. Reproduce it on your models with
[`tools/eval_brain.py`](tools/eval_brain.py) (16 English commands over invented sessions): Gemini 3.5 Flash-Lite, 32 of
32 over two rounds, median 0.92 s. Haiku through an API key isn't measured yet — it's one provider class away.

**Checks live in code, not in the prompt.** A small model forgets a rule; code doesn't. They are keyword checks
(English and Russian), not understanding, so each one fails closed — when in doubt, walkie asks:

- A task goes out only when your words ask to pass something on — not "tell me…", not "don't tell…", not a question
  about it ("did you tell…?"; "can you tell…?" does ask) — and name the session (or it's the only one, or you named
  it a phrase ago and say "it"). Otherwise: "Send that to Backend?"
- The text must be your own words: every word of the model's text must be one you said (compared by its first five
  letters; only the small words that join yours, like "the" or "to", are let through). A word changed or added, or a
  "yes" you never said, and walkie reads it back first. The same goes for a slash command's arguments and for the
  question to the senior.
- And it must be all of them: a text that keeps less than half of what you dictated for the session ("compact" out of
  a dictated paragraph) is not sent — "Send all of it?", and "yes" sends your words whole. The same text to the same
  session twice within two minutes goes once, unless you say "again".
- A new session needs "new/start" in your words, the senior needs "senior", a stop needs "stop", a slash command its
  own name — and none of them counts when it's negated or asked about ("did you compact…?"); "/clear" and "/goal"
  always ask first.
- Whatever agents wrote — transcripts, tab names, walkie's own news — reaches the model framed as data. After it
  reads a session, the model may only talk.

**Examples beat prohibitions.** A "don't repeat yourself" line in the prompt changed nothing (5 of 5 still repeated)
and made the model open tabs nobody asked for (3 of 5). An example — "My bad. I can hear you now — say it again." — took
invented "I fixed it" claims from one in two to zero in eight. And a small model makes one call per phrase, picked by
the verb, so "show it and tell me what's there" got its own tool.

**Everything on the wire is signed, both ways.** The plugin and the bridge sign each request with an HMAC of a token
that never leaves your disk, and take an answer only with walkie's own signature on it; the port is bound
exclusively. A program that grabs the port gets nothing and can't steer your sessions or your editor. Signed isn't
encrypted: the link is plain HTTP on `127.0.0.1`, so something able to capture loopback traffic (usually admin or root)
could read the prompts and tab names on it, but not forge or replay a request. The plugin asks
"anything for me?" and never holds the request open — that would hold Claude Code itself (a prompt typed behind a
running turn started up to 20 s late when it did).

**The senior can only read.** `--tools Read,Grep,Glob`, no shell, no web, no edits; the question goes in on stdin,
never on a command line; it never gets your home folder; key and credential files are on a denylist.

**Keystrokes are the last resort.** Only for Codex, whose chat box takes no input from outside; only on Windows; only
when you turn it on (`WALKIE_CODEX_TYPING=1`) — walkie can't check where the focus is inside VS Code. It waits for your
hands to leave the keyboard, and stops if VS Code leaves the front or you start typing.

## Configuration

Everything is in `~/.walkie/config.env` — [the annotated example](walkie/config.env.example) lists every setting:

| Setting | Default | |
|---|---|---|
| `WALKIE_VOICE` | `onwK4e9ZLuTAKqWW03F9` (Daniel) | any ElevenLabs voice id |
| `WALKIE_NAME` | `Jarvis` | what it calls itself |
| `WALKIE_LANGUAGE` | `en` | what you speak; empty = auto |
| `WALKIE_WAKE_MODEL` / `_THRESHOLD` | `hey_jarvis_v0.1` / `0.5` | your own openWakeWord model; lower hears you more easily |
| `WALKIE_LLM_URL` / `_MODEL` / `_KEY` | — | any OpenAI-compatible brain |
| `WALKIE_SPARE_URL` / `_MODEL` / `_KEY` | — | a spare brain, asked when the first is slow or fails |
| `WALKIE_SENIOR` / `_MODEL` / `_DIRS` | on / `opus` / — | the senior, and extra folders it may read |
| `WALKIE_WATCH` | `claude,codex` | which agents to follow |
| `WALKIE_CODEX_TYPING` | off | type into Codex (Windows) |
| `WALKIE_BARGE_IN` | on | talk over walkie to cut it short |
| `WALKIE_OPEN_LINE_S` | `12` | follow-ups without the wake word |

**Make it yours:** write `~/.walkie/persona.md` — who the assistant is, how it talks, how much it jokes. Start from
[`walkie/prompts/persona.md`](walkie/prompts/persona.md); `{name}` becomes `WALKIE_NAME`. The rules about tools and
safety stay in [`rules.md`](walkie/prompts/rules.md).

## Hack it

walkie is meant to be forked. Each part sits behind a tiny interface:

| To swap | Write | Then |
|---|---|---|
| speech-to-text (Deepgram, local Whisper…) | a class with `open/push/result/heard/commit/close` and `failed` | a line in `stt.make_listener` |
| the voice (OpenAI TTS, Piper…) | `speech(text) -> Iterator[bytes]` (16 kHz PCM) and `tags` | a line in `tts.make_voice` |
| the brain | `name` and `call(system, turns, tools, timeout) -> Reply` | a line in `llm.make_models` |
| the wake word | train with [openWakeWord](https://github.com/dscripka/openWakeWord) | `~/.walkie/models/<name>.onnx` + `WALKIE_WAKE_MODEL` |
| another agent (watch only) | a watcher with `poll(now) -> (sessions, events)` | add it in `__main__.make_watchers`; to talk to it, a route in `hands.Hands.send` |
| typing on macOS / Linux | `Keyboard` (`ready`, `type_and_send`) | return it from `keyboard.make_keyboard` |
| your language | in `brain`: `ASKS`, `TO_WALKIE`, `NEGATED`, `ASKED_ABOUT`, `REFERS`, `COMMON`, `JOINING`, `COMMANDS_ASKED`; in `radio`: `YES` / `CANCEL`, the greetings in `without_name` | — (miss `NEGATED` and "don't tell…" would send) |

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Security and privacy

What leaves your machine:

- **To ElevenLabs:** your speech, from the moment you start talking to walkie until the phrase ends; up to twenty
  short names as recognition hints — walkie's own and your sessions'; and what walkie says — which quotes your agents'
  answers.
- **To your brain's provider:** what you say, as text, and the last half hour of the conversation; the digest — each
  session's name, folder name and state, what it was asked and said last, its latest steps and what it asks
  permission for (a command or a path), the names of closed sessions and Codex threads, tab names; and what walkie
  reads on your request.
- **To Anthropic, through Claude Code, when you ask the senior** (on by default; `WALKIE_SENIOR=0` turns it off): your
  question, the digest, and the files and transcripts the senior reads.
- **Nothing else.** The wake word, the token and the senior's notes stay on your disk.

On your machine: the link listens on `127.0.0.1` only, bound exclusively; every request and answer is signed with a
token in `~/.walkie/link.token` (in your profile folder; mode 0600 on macOS/Linux, like `config.env` with your keys)
that never goes on the wire. That token is the right to put prompts into your sessions as you: any program running
as you can read it — your agents included. The plugin never types — it hands Claude Code your prompt. The senior
reads only your live sessions' folders and transcripts (and the folders in `WALKIE_SENIOR_DIRS`, if you list any),
never your home folder, with a denylist of key-file names (`.env`, `*.pem`, `.ssh/`,
`.credentials.json`, `auth.json`, …). A link inside a project that points outside it is not followed: Claude Code
resolves it and refuses (checked with a junction on Windows).

How to report a hole, and what is and isn't defended: [SECURITY.md](SECURITY.md).

## Limitations

- **Codex:** walkie follows the thread in its side bar, not every Codex thread at once; typing into it is Windows-only
  and opt-in.
- **Live on Windows only so far**; macOS and Linux pass the tests in CI.
- **The wake word** is the stock English "Hey Jarvis" model; with a strong accent, train your own. Its pretrained
  models are non-commercial (CC BY-NC-SA 4.0) — for use at work, train your own.
- **In an open conversation** walkie sometimes answers words that weren't for it (1 of 5 in my test); two phrases in a
  row that it leaves unanswered close the line.
- **One VS Code window** is steered at a time: the one you used last. VS Code Insiders isn't supported: `walkie setup`
  installs the bridge with the `code` command, the `claude` inside the extension is looked for in `~/.vscode`, and
  Codex typing looks for VS Code's window.

## FAQ

**Terminal only, no VS Code?** Yes: terminal sessions write the same transcripts and load the same plugin, so news,
sending, stopping, slash commands and the senior all work. Showing a tab, opening a new or a closed session and Codex
need VS Code.
**Cursor, Windsurf, other agents?** walkie reads Claude Code and Codex transcripts. Another agent is a watcher class.
**Fully local?** Swap the speech-to-text, the voice and the brain for local ones (see Hack it) and turn the senior off
(`WALKIE_SENIOR=0`, it is Claude Code in the cloud); the wake word already is local.
**Bluetooth headset sounds like a phone call?** While the microphone is open, most headsets switch to their call
profile. A wired or USB headset avoids it.
**What if Claude Code changes its plugin API?** Then the plugin needs an update; `claude plugin validate
plugin/walkie-link` shows what it hooks and calls.

## Troubleshooting

`walkie doctor` names what's missing. The usual ones: no `claude` found (set `WALKIE_CLAUDE`); the plugin not loaded
(restart the session); the bridge missing (`walkie setup`, or install `~/.walkie/walkie-bridge-*.vsix` from VS Code's
Extensions view); the port taken (another walkie is running, or set `WALKIE_PORT` for walkie, Claude Code and VS Code
alike — walkie writes the port it uses to `~/.walkie/link.port`); a silent microphone on macOS (the permission above).

## Uninstall

`walkie setup --remove` takes the plugin out of Claude Code's settings (backed up first) and the bridge out of VS
Code; a plugin you added with `/plugin install` comes out with `/plugin uninstall walkie-link`. Then
`pipx uninstall walkie-agents` (or `uv tool uninstall walkie-agents`; from a clone, delete it) and delete `~/.walkie`
(models, token, keys, the senior's notes).

## Authors

- **Konstantin_Arhitect** — the idea, the product calls, and a week of "this is wrong, redo it" by voice from the
  couch. [@LasVegas_Greed](https://x.com/LasVegas_Greed) on X · [@Nebulyai](https://t.me/Nebulyai) on Telegram ·
  [GitHub](https://github.com/Arhitect-Nagual-Agent)
- **Claude Opus 5.5** (Anthropic) — wrote walkie, in Claude Code, by being talked to.
- **Claude Fable 5.2** (Anthropic) — audited the radio walkie grew out of and laid out the plan it was rebuilt by.
- **Laziness** — the engine of progress. None of this exists if getting up from the couch were easy.

## Related

- [Eternal Nagual](https://github.com/Arhitect-Nagual-Agent/Eternal-Nagual) — an autonomous agent by the same author.

## Credits

The wake word runs [openWakeWord](https://github.com/dscripka/openWakeWord)'s models (downloaded, not bundled). Speech
by [ElevenLabs](https://elevenlabs.io).

walkie is not affiliated with Anthropic, OpenAI, Google, Microsoft, ElevenLabs or Marvel. Claude and Claude Code are
trademarks of Anthropic; Codex of OpenAI; VS Code of Microsoft; J.A.R.V.I.S. is a Marvel character.

## License

MIT © 2026 Konstantin_Arhitect — [X @LasVegas_Greed](https://x.com/LasVegas_Greed) · [Telegram @Nebulyai](https://t.me/Nebulyai)
