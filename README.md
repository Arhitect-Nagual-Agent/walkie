# walkie

[![CI](https://github.com/Arhitect-Nagual-Agent/walkie/actions/workflows/ci.yml/badge.svg)](https://github.com/Arhitect-Nagual-Agent/walkie/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
![Claude subscription only](https://img.shields.io/badge/Claude-subscription%20only-D97757)
![Tested on Windows 11](https://img.shields.io/badge/tested%20on-Windows%2011-0078D4)
![macOS and Linux](https://img.shields.io/badge/macOS%20%2F%20Linux-tests%20pass%2C%20not%20yet%20tried%20live-lightgrey)

Watch it run — short real clips, no scripts: [YouTube](https://www.youtube.com/@walkie.heyjarvis) ·
[TikTok](https://www.tiktok.com/@walkie.heyjarvis) · [Instagram](https://www.instagram.com/walkie.heyjarvis/) ·
on X: [@NagualBOT](https://x.com/NagualBOT)

**A walkie-talkie for your coding agents in VS Code — free and open source (MIT).** Put on a headset and walk away from
the keyboard: walkie tells
you when a Claude Code or Codex session is done or waiting for you, and puts your answer into that session. Made for
VS Code with Claude Code in its tabs and Codex in its side bar: walkie shows and opens the tabs and sessions there too
(your words reach Codex by typing: Windows, opt-in). Claude Code in a terminal works as well — without the tabs and
Codex.

It thinks with Claude Code on your Claude subscription — a live session, Opus by default — so the only key it needs
is ElevenLabs'.

> **Tested on Windows 11.** walkie grew out of a radio its author uses every day on Windows 11 with VS Code; since
> 1 December 2026 that radio has thought the way walkie 0.2.0 does, with a live Claude Code session. 0.2.0 itself was
> tested there with the whole suite, a live run of its brain over 16 commands, and its voice end to end without a
> microphone — a phrase in ElevenLabs' voice through Scribe, the brain and the voice's socket
> ([the numbers](#why-a-live-claude-code-session)). On macOS and Linux the suite passes in CI on every push, but nobody
> has run walkie there live yet. If you do, please [open an issue](https://github.com/Arhitect-Nagual-Agent/walkie/issues)
> — what worked and what didn't.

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
- **Talks as it thinks.** Its brain is a live Claude Code session on your Claude plan: you hear its first word about
  2.6 s after you stop talking, while the rest is still being written — and you can talk over it.
- **Knows all your sessions.** It reads the transcripts Claude Code and Codex already write: who's working and for
  how long, what each one said last, which one asks you something. Nothing to set up per session. It remembers what
  you asked each one through it for two days, so "the chat where we picked a laptop" is found whatever its tab is
  called now.
- **Tells you what needs you.** "Docs is waiting for you: push them to main?" "Backend is done: all 42 tests pass."
  "API needs your permission to run a command." (Done is announced after turns of three minutes or more, in a
  sentence on what the session did — retold by Haiku on your plan, about three seconds — not its first words.)
- **Passes your words on.** "Tell the backend to add tests" lands in that session as your own prompt — through a small
  Claude Code plugin, not keystrokes; a busy session gets it after its current turn. If the text isn't your own
  words, walkie reads it back first. "Type it into the backend, I'll send it myself" only puts your words into that
  session's prompt box, after whatever you had typed there — you read it and press Enter.
- **Moves your editor.** Shows a session's tab, reopens one of the last five Claude Code sessions you closed in the
  past two days by name, opens one of your ten newest Codex threads — through a VS Code extension that uses VS Code's
  own API. "Close app.py", "pin the backend tab", "open the README of the API", "save all" — a tab only when you name
  it, a file only from your sessions' folders, found by walkie by the name you said.
- **Tells you what VS Code knows.** "Any errors?" — what's in Problems, the worst files first; "what's not
  committed?" — each repository's branch, changes, ahead and behind; "how much room is left?" — each disk's free
  space (sizes only: nothing in a file is read); "find my invoice files", "what's in Downloads?" — names, sizes and
  dates from your sessions' folders, Downloads, Desktop and Documents; "what's the total in report.md?" — the file is
  read by a reader of its own (Haiku on your plan, the file's folder only), and the brain hears only its short answer;
  "what's the weather in Da Nang?" — searched on the web the same way, in your own words.
- **Stops, compacts, switches models.** "Stop the backend", "compact the docs session", "switch it to Sonnet".
- **Runs Codex too** (Windows, with Codex typing on). "Start a new Codex session: bump the base image" opens a new
  thread in Codex and types the task in; "compact the Codex session" types Codex's own `/compact` — likewise `/goal`,
  `/plan` and `/status`. What Codex then does shows in its panel: walkie says it typed the command, not that it ran.
- **Answers short phrases on its own.** "Are you there?", "repeat", "go on" (the rest of an answer you cut), "be
  quiet" (an hour without its own news), "you can talk again", "thanks" — at once, in English or Russian, with no
  model call. "Stop" or "not that" right after walkie sent a text stops the turn that text started; "try again" after
  a refusal that passes (you were typing, VS Code wasn't in front, a tab didn't come up) repeats it. "Read it word for
  word" reads a session's last message as it is — no retelling — in pieces of about 900 characters; "next" for more.
  Said at the end of a longer phrase after its name — "…, Jarvis, are you there?" — they are heard too. "Take a note
  for docs" — "Go ahead." — and what you dictate next, up to five minutes and ended by a pause of 2.5 s, goes into
  that session whole. "Close file access" shuts walkie out of your files at once; only `walkie files on`, typed at
  the keyboard, lets it back in. "Think on Sonnet" (Opus, Haiku, Fable) moves walkie's own brain to that model and
  keeps it for the next start — it works even when the brain doesn't answer.
- **Remembers, if you want it to.** With `WALKIE_DIARY=1` it keeps a diary on your disk — every exchange, by day, in
  Markdown (Obsidian opens the folder as it is) — and "what did I say yesterday about the API?" reads it back.
- **Has a senior for real questions.** "Ask the senior what's left in the API project" goes to a long-lived Claude
  Code session (Opus, read-only) that reads the project and the sessions' transcripts, then tells you the point and
  keeps the details in a note — "what did the senior say?" reads it to you, "open the senior's note" puts it in front
  of you. The same question within half an hour gets its last answer at once; walkie's brain knows what the senior is
  thinking about; with file access closed, it reads the sessions' transcripts only.

## How it's different

If you want to dictate into one agent, voice mode and dictation tools do it well. walkie is for when five agents
run at once and you want to know which one needs you.

| | voice input (dictation, voice mode) | walkie |
|---|---|---|
| Who talks first | you | you — and walkie, when a session finishes or waits for you |
| Which agents | the window in front of you | every Claude Code tab in VS Code + the Codex thread in its side bar (terminal Claude Code too) |
| How your words get in | typed or pasted into the focused box | a plugin inside each Claude Code session (Codex: typed, Windows, opt-in) |
| What you hear | your agent's reply, read out | one line per session: who works, who's done, who waits |
| Thinking | the agent you talk to | a live Claude Code session that talks as it thinks; a read-only one for questions that take thought |

## What you need

| | What for | Notes |
|---|---|---|
| **ElevenLabs API key** | **Scribe** (speech-to-text, realtime) and **Eleven v4** (the voice). Just the API — no ElevenLabs agent, no Conversational AI. | Billed by ElevenLabs on your plan: recognition only while you talk to walkie, speech only for its replies. |
| **Claude Code, signed in with your Claude plan** | walkie's brain — a live session, Opus by default ([why](#why-a-live-claude-code-session)) — the senior, and the plugin that puts your words into sessions. | Any plan with Claude Code: Pro, Max, Ultra, Team or Enterprise (`claude auth login`). walkie hands Claude Code no API key, so while it is signed in with your Claude account the brain runs on your plan's limits — the ones your coding sessions use — and is never billed per token: `walkie doctor` checks how it is signed in, and `walkie run` warns when it isn't your Claude account. The `claude` CLI is found on PATH, at the native installer's place or inside the VS Code extension — or set `WALKIE_CLAUDE`. Tested with 2.1.334; the plugin uses Claude Code's hooks-module API, which is young. |
| **VS Code** | Where walkie lives: it shows tabs, opens new and closed sessions, reaches Codex. | Without it, Claude Code in a terminal still gets the news and your words — no tabs, no Codex. |
| **A headset** | Recommended. With speakers, set `WALKIE_BARGE_IN=0`. | |
| Python 3.10+ | | macOS ships 3.9: `brew install python@3.12`. |

**Your voice, your choice:** pick any voice in the [ElevenLabs Voice Library](https://elevenlabs.io/app/voice-library)
and put its id into `WALKIE_VOICE`.

**Platforms:** tested on Windows 11. macOS and Linux run the test suite in CI on every push to `main` and every pull
request, but haven't been used live yet — reports welcome.

## Quick start

**Let your agent do it.** Paste this into Claude Code or Codex:

```text
Install walkie for me from https://github.com/Arhitect-Nagual-Agent/walkie — follow its AGENTS.md.
```

**Or yourself, in two commands** (Python 3.10+, with [pipx](https://pipx.pypa.io) or [uv](https://docs.astral.sh/uv/)):

```bash
pipx install git+https://github.com/Arhitect-Nagual-Agent/walkie    # or: uv tool install git+https://github.com/Arhitect-Nagual-Agent/walkie
walkie setup      # wake-word models, the Claude Code plugin, the VS Code bridge — then it asks for your ElevenLabs key
```

Linux: `sudo apt install libportaudio2` first. Claude Code must be signed in with your Claude account
(`claude auth login`, if it isn't). Then:

```bash
walkie doctor          # your key, Claude Code and your Claude plan, audio, models, the plugin, the bridge (--json for agents)
walkie say "Hello"     # your voice and your speaker, in one go
walkie status          # whether walkie runs (its brain, file access), and what it sees in your sessions right now
walkie run             # "Hey Jarvis…"
walkie stop            # stops the walkie that runs, from any terminal
walkie autostart on    # walkie starts when you sign in, with no window (off takes it away)
```

To hack on it, from a clone: `git clone https://github.com/Arhitect-Nagual-Agent/walkie && cd walkie`, a venv,
`pip install -e ".[dev]"`, `pytest`. Your ElevenLabs key lives in `~/.walkie/config.env` (only you can read it);
`walkie setup` asks for it, or write it there yourself.

**Coming from 0.1?** Install it again the way you did (with pipx:
`pipx install --force git+https://github.com/Arhitect-Nagual-Agent/walkie`; from a clone: `git pull`), then run
`walkie doctor`: it names the 0.1 brain's settings left in your `config.env` (`GEMINI_API_KEY`, `WALKIE_LLM_*`,
`WALKIE_SPARE_*`), which walkie no longer reads — delete them. The plugin and the VS Code bridge haven't changed.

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
            eyes    transcripts ─▶ digest ─▶  brain    a live Claude Code session (Opus, your Claude plan)
                    ~/.claude/projects          │      speaks as it writes, or acts with a JSON
                    ~/.codex/sessions           ▼
 headset ◀─ voice   Eleven v4 ◀─ what to say   hands ─ link on 127.0.0.1 ─┬─ plugin inside each Claude Code session
                                                │                         ├─ VS Code bridge: tabs, sessions, threads
                                                │                         └─ keyboard → Codex (Windows, opt-in)
            senior  Claude Code, Opus, read-only ◀─ questions that take thought
```

~5,000 lines of Python, a 300-line VS Code extension and a 300-line Claude Code plugin — one evening's read. Each
part is one file with one job:

| File | Job |
|---|---|
| [`walkie/radio.py`](walkie/radio.py) | the loop: wake → listen → think → speak + act → open line; news when idle |
| [`walkie/brain.py`](walkie/brain.py) | the digest, the tools, the decisions — and the checks held in code |
| [`walkie/claude_live.py`](walkie/claude_live.py) | the brain's live Claude Code session: stream-json both ways, no tools of its own, no API key |
| [`walkie/speech.py`](walkie/speech.py) | the brain's words, said while it writes them — and cut where you talked over them |
| [`walkie/prompts/`](walkie/prompts) | `persona.md` (who it is — yours to rewrite), `rules.md`, `tags.md` |
| [`walkie/sessions.py`](walkie/sessions.py) | the eyes: Claude Code and Codex transcripts → sessions and events |
| [`walkie/link.py`](walkie/link.py) | the local server the plugin and the bridge talk to, signed both ways |
| [`walkie/hands.py`](walkie/hands.py) | actions → plugin / bridge / keyboard, outcomes in plain words |
| [`walkie/lookup.py`](walkie/lookup.py) | what walkie reads on request: Problems and git (bridge), the senior's last note, a file by the name you said |
| [`walkie/senior.py`](walkie/senior.py) | the senior Claude Code session |
| [`walkie/llm.py`](walkie/llm.py) | what a brain must be (`Model`) — for whoever swaps it |
| [`walkie/stt.py`](walkie/stt.py), [`tts.py`](walkie/tts.py), [`wake.py`](walkie/wake.py), [`audio.py`](walkie/audio.py) | ears and voice |
| [`walkie/keyboard.py`](walkie/keyboard.py) | typing into Codex, guarded |
| [`plugin/walkie-link`](plugin/walkie-link) | the Claude Code plugin (a hooks module) |
| [`vscode/walkie-bridge`](vscode/walkie-bridge) | the VS Code extension |

The details — threads, the conversation, the wire, the transcripts — are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Why it's built this way

**One live session to talk, another to think.** In a voice conversation a pause longer than two seconds feels broken.
walkie's brain is a Claude Code session kept running: the wake word starts it, so it's up by the time you finish your
sentence, and its words go to the voice while it's still writing them. Anything that takes real digging goes to the
senior, a read-only Claude Code session allowed to take a minute.

### Why a live Claude Code session

walkie 0.1 thought with Gemini Flash-Lite through an API key, because a Claude Code started for each phrase was too
slow for a voice: Haiku took 3.5 s a phrase against Flash-Lite's 1.4 s (28 of my own commands, November 2026) — every
call starts a process. A session kept running takes that start-up away, and the model's words are said as they come.
So 0.2.0 thinks with Opus on the Claude plan you already have, and the only key it needs is ElevenLabs'.

Measured on Windows 11 with Claude Code 2.1.334 and Opus, 2 December 2026 (walkie at below-normal priority):

| | Median | Range | Measured by |
|---|---|---|---|
| **You stop talking → walkie's first sound** | **2.56 s** | 2.35–2.58 s | [`tools/measure_voice.py`](tools/measure_voice.py): 3 phrases, end to end |
| — Scribe's text (it waits for 0.8 s of silence first) | 1.22 s | 1.17–1.31 s | the same |
| — the brain's first words | 0.88 s | 0.88–0.95 s | the same |
| — the voice's first sound | 0.38 s | 0.25–0.45 s | the same |
| The phrase → the brain's first word or its decision | 1.19 s | 0.81–2.39 s | [`tools/eval_brain.py`](tools/eval_brain.py): 16 commands over invented sessions |
| Commands done right | 14 of 16 | | the same; both misses offered to ask the senior and waited for a yes |
| The brain's memory | | 221–248 MB | one `claude` process, let go after 5 idle minutes |

The first sound doesn't include your audio device's own delay. Run both on your machine: `eval_brain.py` needs only
Claude Code; `measure_voice.py` spends a little of your ElevenLabs quota.

**Checks live in code, not in the prompt.** A model forgets a rule; code doesn't. They are keyword checks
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

**Examples beat prohibitions** (learned on 0.1's small brain). A "don't repeat yourself" line in the prompt changed
nothing (5 of 5 still repeated) and made the model open tabs nobody asked for (3 of 5). An example — "My bad. I can
hear you now — say it again." — took invented "I fixed it" claims from one in two to zero in eight. And a small model
made one call per phrase, picked by the verb, so "show it and tell me what's there" got its own tool.

**Everything on the wire is signed, both ways.** The plugin and the bridge sign each request with an HMAC of a token
that never leaves your disk, and take an answer only with walkie's own signature on it; the port is bound
exclusively. A program that grabs the port gets nothing and can't steer your sessions or your editor. Signed isn't
encrypted: the link is plain HTTP on `127.0.0.1`, so something able to capture loopback traffic (usually admin or root)
could read the prompts and tab names on it, but not forge or replay a request. The plugin asks
"anything for me?" and never holds the request open — that would hold Claude Code itself (a prompt typed behind a
running turn started up to 20 s late when it did).

**The senior can only read.** `--tools Read,Grep,Glob`, no shell, no web, no edits; the question goes in on stdin,
never on a command line; it never gets your home folder; key and credential files are on a denylist. It answers in
two fields, by a JSON schema — the point, which you hear, and the details, kept as a note — and it gets your own words
beside the brain's wording of the question.

**Keystrokes are the last resort.** Only for Codex, whose chat box takes no input from outside; only on Windows; only
when you turn it on (`WALKIE_CODEX_TYPING=1`) — walkie can't check where the focus is inside VS Code. It waits for your
hands to leave the keyboard, and stops if VS Code leaves the front or you start typing.

## Configuration

Everything is in `~/.walkie/config.env` — [the annotated example](walkie/config.env.example) lists every setting:

| Setting | Default | |
|---|---|---|
| `WALKIE_VOICE` | `onwK4e9ZLuTAKqWW03F9` (Daniel) | any ElevenLabs voice id |
| `WALKIE_NAME` | `Jarvis` | what it calls itself |
| `WALKIE_LANGUAGE` | `en` | what you speak; empty = auto (see [Languages](#languages)) |
| `WALKIE_WAKE_MODEL` / `_THRESHOLD` | `hey_jarvis_v0.1` / `0.5` | your own openWakeWord model; lower hears you more easily |
| `WALKIE_DIARY` | off | `1`: every exchange kept in `~/.walkie/diary`, a Markdown file a day; "what did I say yesterday…?" reads it |
| `WALKIE_BRAIN_MODEL` | `opus` | the brain's model: an alias Claude Code knows (`sonnet`, `haiku`) or a full name; "think on Sonnet" overrides it until you change it |
| `WALKIE_CLAUDE` | found by itself | the `claude` walkie runs |
| `WALKIE_TTS_MODEL` | `eleven_v4_turbo` | with v4 the answer is said while it's written; with other models, once it's written |
| `WALKIE_SENIOR` / `_MODEL` / `_EFFORT` / `_DIRS` | on / `opus` / `medium` / — | the senior, how hard it thinks, and extra folders it may read |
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
| the voice (OpenAI TTS, Piper…) | `speech(text) -> Iterator[bytes]` (16 kHz PCM), `tags`, and `stream()` — None if it can't take words as they're written | a line in `tts.make_voice` |
| the brain | a `llm.Model`: `call(system, turns, tools, timeout, …) -> Reply` — words as they come, or tool calls — and `prepare`, `warm`, `hear`, `forget`, `close` | pass it to `Brain` in `__main__.build` |
| the wake word | train with [openWakeWord](https://github.com/dscripka/openWakeWord) | `~/.walkie/models/<name>.onnx` + `WALKIE_WAKE_MODEL` |
| another agent (watch only) | a watcher with `poll(now) -> (sessions, events)` | add it in `__main__.make_watchers`; to talk to it, a route in `hands.Hands.send` |
| typing on macOS / Linux | `Keyboard` (`ready`, `type_and_send`) | return it from `keyboard.make_keyboard` |
| your language | a file `walkie/lang/<code>.py` — its words for walkie's checks, as [`walkie/lang/__init__.py`](walkie/lang/__init__.py) describes; "yes" and "no" in `walkie/lang/_yes_no.py` | — (miss its «not»s and "don't tell…" would send) |

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Security and privacy

What leaves your machine:

- **To ElevenLabs:** your speech, from the moment you start talking to walkie until the phrase ends; up to twenty
  short names as recognition hints — walkie's own and your sessions'; and what walkie says — which quotes your agents'
  answers, with keys and mail addresses taken out first.
- **To Anthropic, through Claude Code — the brain:** what you say, as text, and the last half hour of the
  conversation; the digest — each session's name, folder name and state, what it was asked and said last, its latest
  steps and what it asks permission for (a command or a path), the names of closed sessions and Codex threads, tab
  names; and what walkie reads on your request — a session's last messages, and when you ask for them VS Code's Problems
  (file paths and the first message of each), git's state (repository paths, branch, counts), the senior's last
  note, your disks' sizes, or the names, sizes and dates of files and folders you ask about (in your sessions'
  folders, Downloads, Desktop and Documents — never what is inside them; «close file access» stops that). It runs as your own Claude Code session would — your account, your
  plan — but with no tools, none of your MCP servers, settings, hooks or plugins, without your CLAUDE.md and memory
  (where your Claude Code has `--safe-mode`), and it isn't saved as a session.
- **To Anthropic, through Claude Code, when you ask what is in a file:** that one file, read by a Claude Code of its
  own — Haiku, Read and Grep only, the file's folder and no other, without your CLAUDE.md and memory, nothing kept; the
  brain gets its short answer. A key file (`.env`, `*.pem`, `id_rsa`, `credentials*`, …) is never read: walkie
  refuses it by name, and that Claude Code has the senior's denylist — a file that asks for the key beside it gets none.
- **To Anthropic, through Claude Code, when a session finishes a long turn:** its last message (the end of it, 4,000
  characters at most), retold in a sentence by a Claude Code of its own — Haiku, no tools, nothing kept.
- **To Anthropic, through Claude Code, when you ask to search the web:** your query, in your own words (a query that
  isn't yours is not sent) — searched by a Claude Code of its own with WebSearch alone, without your CLAUDE.md and
  memory.
- **To Anthropic, through Claude Code, when you ask what you said before** (the diary, `WALKIE_DIARY=1`): the
  exchanges of your diary that match your question, at most 3,000 characters, to the brain. The diary itself stays on
  your disk, with no key or mail address in it.
- **To Anthropic, through Claude Code, when you ask the senior** (on by default; `WALKIE_SENIOR=0` turns it off): your
  question and your own words, the digest, and the files and transcripts the senior reads.
- **Nothing else.** The wake word, the token, the senior's notes and what you asked each session (two days, in
  `~/.walkie/errands.json`, no key or mail address in it) stay on your disk.

On your machine: the link listens on `127.0.0.1` only, bound exclusively; every request and answer is signed with a
token in `~/.walkie/link.token` (in your profile folder; mode 0600 on macOS/Linux, like `config.env` with your key)
that never goes on the wire. That token is the right to put prompts into your sessions as you: any program running
as you can read it — your agents included. walkie's own Claude Code runs get no API key, gateway or model setting
from your environment, and nothing of the Claude Code session you started walkie from. The plugin never types — it
hands Claude Code your prompt. The senior reads only your live sessions' folders and transcripts (and the folders in
`WALKIE_SENIOR_DIRS`, if you list any), never your home folder, with a denylist of key-file names (`.env`, `*.pem`,
`.ssh/`, `.credentials.json`, `auth.json`, …). A link inside a project that points outside it is not followed: Claude
Code resolves it and refuses (checked with a junction on Windows).

How to report a hole, and what is and isn't defended: [SECURITY.md](SECURITY.md).

## Languages

walkie hears some ninety languages (ElevenLabs Scribe), and its brain answers in yours. What it does on your word is
held by checks in code, and those know the words of English and Russian — and of every language with a file in
[`walkie/lang/`](walkie/lang/__init__.py): Spanish, Portuguese, French, German, Italian, Ukrainian, Polish, Turkish,
Vietnamese and Indonesian so far, each with tests of real phrases. In those, an order is done as in English, and the
short phrases ("are you there?", "be quiet", "thanks") are walkie's own too; an order said in a way its file doesn't
know is asked about. In any other language it is careful rather than deaf: an action your words
can't be checked for is asked first ("Stop Docs?"), and a "yes" in any of some seventy languages does it ("sí",
"ja", "はい", "네"…); a "no" drops it. The language of each phrase is the one Scribe hears (from some four words), else
`WALKIE_LANGUAGE`. Set that one if you speak something else than English: a short phrase is told by it. walkie's own
words ("Sent to Docs.") are English for now.

To teach walkie your language, add one file — the words that ask for an action, the «not»s, the short phrases — as
`walkie/lang/__init__.py` describes, with a test of real phrases; a pull request is welcome.

## Limitations

- **Codex:** walkie follows the thread in its side bar, not every Codex thread at once; typing into it is Windows-only
  and opt-in.
- **Live on Windows only so far**; macOS and Linux pass the tests in CI.
- **A Claude plan with Claude Code is a must.** The brain runs on no API key (walkie gives Claude Code none), nor on
  Bedrock or Vertex; Claude's free plan has no Claude Code.
- **Its limits are your plan's.** Each phrase is a short turn on the plan your coding sessions use; when the plan's
  limit refuses it, walkie says "My Claude subscription has hit its limit, so I did nothing."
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

`walkie doctor` names what's missing. The usual ones: no `claude` found (set `WALKIE_CLAUDE`); Claude Code not signed
in (`claude auth login`) or too old for the brain (`claude update`); the plugin not loaded (restart the session); the
bridge missing (`walkie setup`, or install `~/.walkie/walkie-bridge-*.vsix` from VS Code's Extensions view); the port
taken (another walkie is running, or set `WALKIE_PORT` for walkie, Claude Code and VS Code alike — walkie writes the
port it uses to `~/.walkie/link.port`); a silent microphone on macOS (the permission above).

## Uninstall

`walkie setup --remove` takes the plugin out of Claude Code's settings (backed up first) and the bridge out of VS
Code; a plugin you added with `/plugin install` comes out with `/plugin uninstall walkie-link`. Then
`pipx uninstall walkie-agents` (or `uv tool uninstall walkie-agents`; from a clone, delete it) and delete `~/.walkie`
(models, token, your key, the senior's notes).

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
by [ElevenLabs](https://elevenlabs.io). The brain and the senior are [Claude Code](https://claude.com/product/claude-code).

walkie is not affiliated with Anthropic, OpenAI, Microsoft, ElevenLabs or Marvel. Claude and Claude Code are
trademarks of Anthropic; Codex of OpenAI; VS Code of Microsoft; J.A.R.V.I.S. is a Marvel character.

## License

MIT © 2026 Konstantin_Arhitect — [X @LasVegas_Greed](https://x.com/LasVegas_Greed) · [Telegram @Nebulyai](https://t.me/Nebulyai)
