# Security

walkie puts prompts into your coding agents' sessions as you. Treat it like anything else that can type for you.

## Reporting a hole

Open a private report: **Security → Report a vulnerability** on this repository (GitHub's private advisories). Please
don't open a public issue for something that lets a stranger act in someone's sessions. You'll get an answer within a
week; walkie is one person's weekend project, so "within a week" is honest, not slow on purpose.

## What is defended

| Against | How |
|---|---|
| A program that sits on walkie's port while it is down, or listens on the wire | Every request and every answer is signed (HMAC-SHA256) under a token that never leaves your disk; the port is bound exclusively. It learns nothing and is not obeyed. |
| A replayed request | A nonce is taken once; a clock more than 30 s off is refused. |
| The fast model doing what you didn't ask — by its own mistake, or talked into it by a text an agent wrote (a web page it read, a file, another session's answer) | Checks in code, not in the prompt: a task, a stop or a slash command goes out only when your own words ask for it and name the session; a text, a command's arguments or a question for the senior that isn't made of your words is read back to you first; `/clear` and `/goal` always ask; after it reads a session the model may only talk. They are keyword checks, so they fail closed: when in doubt walkie asks. |
| The senior reading what it shouldn't | It is Claude Code with `Read`, `Grep` and `Glob` only — no shell, no edits, no web, none of your MCP servers. It gets your live sessions' folders and transcripts, never your home folder or a drive's root; key and credential files are denied by name; a link inside a project that points outside is not followed. |
| The wake-word models being swapped on the way | Downloaded once and checked against pinned SHA-256 sums. |

## What is not

- **Any program running as you.** It can read `~/.walkie/link.token` and `~/.walkie/config.env`, and then do what
  walkie does. That includes your agents themselves: a session with shell access can read the token. walkie does not
  make a session more powerful than its own permissions already make it, but it is one more way between sessions.
- **What your sessions say.** Their last prompts and answers go to your brain's provider in the digest, and what
  walkie says about them goes to ElevenLabs. A secret printed in a session can travel with them. There is no masking
  of keys yet.
- **The denylist of key files is a list.** A secret in a file with an ordinary name inside a project is readable by
  the senior, as it is by the session working there.
- **Words that weren't for walkie.** For a few seconds after it speaks the line is open without the wake word; with
  other people talking near the microphone, use a headset and keep `WALKIE_OPEN_LINE_S` short.
- **Typing into Codex** (`WALKIE_CODEX_TYPING=1`, Windows) types into whatever has the focus inside VS Code. It is
  off by default for that reason.

## Supported versions

The latest commit on `main`. walkie is alpha.
