# Security

walkie puts prompts into your coding agents' sessions as you. Treat it like anything else that can type for you.

## Reporting a hole

Open a private report: **Security → Report a vulnerability** on this repository (GitHub's private advisories). Please
don't open a public issue for something that lets a stranger act in someone's sessions. You'll get an answer within a
week; walkie is one person's weekend project, so "within a week" is honest, not slow on purpose.

## What is defended

| Against | How |
|---|---|
| A program that sits on walkie's port while it is down, or listens on the wire | Every request and every answer is signed (HMAC-SHA256) under a token that never leaves your disk; the port is bound exclusively. It is not obeyed. Signing is not encryption: the link is plain HTTP on `127.0.0.1`, so something able to capture loopback traffic (usually admin or root) reads the prompts and tab names on it — but can't forge or replay a request. |
| A replayed request | A nonce is taken once; a clock more than 30 s off is refused. |
| The brain doing what you didn't ask — by its own mistake, or talked into it by a text an agent wrote (a web page it read, a file, another session's answer) | It has no hands of its own: a Claude Code session with no tools, none of your MCP servers, settings, hooks or plugins — it can only write words or a JSON of actions, and walkie acts. Checks in code, not in the prompt: a task, a stop or a slash command goes out only when your own words ask for it — not negated, not asked about ("did you stop…?") — and name the session; a text, a command's arguments or a question for the senior with a single word that isn't yours is read back to you first; `/clear` and `/goal` always ask; after it reads a session the model may only talk. They are keyword checks (English and Russian), so they fail closed: when in doubt walkie asks. |
| The senior reading what it shouldn't | It is Claude Code with `Read`, `Grep` and `Glob` only — no shell, no edits, no web, none of your MCP servers. It gets your live sessions' folders and transcripts (and the folders you list in `WALKIE_SENIOR_DIRS`), never your home folder or a drive's root; key and credential files are denied by name; a link inside a project that points outside is not followed. |
| A key in your environment billing the brain per token, or the session you started walkie from leaking into it | walkie's own Claude Code runs get no `ANTHROPIC_*` variable (an API key or token, a gateway's address or headers, a model name), no `MAX_THINKING_TOKENS` or `DISABLE_PROMPT_CACHING*`, and none of Claude Code's variables but its config folder, a `claude setup-token` token, Git Bash's path and `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`. `walkie doctor` says how Claude Code is signed in, never who you are; `walkie run` warns when it isn't your Claude account. |
| A key or a mail address said aloud | What walkie says goes to ElevenLabs only after keys (the providers' key shapes, values named key/token/secret/password, long random strings) and mail addresses are taken out. |
| The wake-word models being swapped on the way | Downloaded once and checked against pinned SHA-256 sums. |

## What is not

- **Any program running as you.** It can read `~/.walkie/link.token` and `~/.walkie/config.env`, and then do what
  walkie does. That includes your agents themselves: a session with shell access can read the token. walkie does not
  make a session more powerful than its own permissions already make it, but it is one more way between sessions.
- **What your sessions say.** Their last prompts and answers go to Anthropic in the brain's digest, and what the
  senior reads goes there too, both through Claude Code; Codex's go the same way. A secret printed in a session can
  travel with them. Only what walkie says aloud is masked, and by shapes: a secret of an unusual shape can still be
  said.
- **The denylist of key files is a list.** A secret in a file with an ordinary name inside a project is readable by
  the senior, as it is by the session working there.
- **Words that weren't for walkie.** For a few seconds after it speaks the line is open without the wake word
  (`WALKIE_OPEN_LINE_S` after an answer, 8 s after news on its own); with other people talking near the microphone,
  use a headset and keep `WALKIE_OPEN_LINE_S` short.
- **Typing into Codex** (`WALKIE_CODEX_TYPING=1`, Windows) types into whatever has the focus inside VS Code. It is
  off by default for that reason.

## Supported versions

The latest commit on `main`. walkie is alpha.
