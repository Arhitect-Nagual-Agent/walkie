"""The smaller parts: settings, the speech-to-text's «heard anything», the brain's wire format, the command line."""
import json
import sys
from pathlib import Path

import httpx
import pytest

from walkie.config import Config, ConfigError, read_env_file
from walkie.llm import Gemini, Tool
from walkie.stt import Scribe

# --- settings ---

def test_a_comment_after_a_value_is_not_part_of_it(tmp_path: Path):
    (tmp_path / "config.env").write_text(
        "﻿WALKIE_WAKE_THRESHOLD=0.4   # lower hears you more easily\n"
        "WALKIE_BARGE_IN=0  # speakers, not a headset\n"
        "WALKIE_MIC=   # empty: the default\n"
        'WALKIE_NAME="Friday # the second"\n', encoding="utf-8")
    config = Config.load({"WALKIE_HOME": str(tmp_path)})
    assert config.wake_threshold == 0.4 and config.barge_in is False and config.mic == ""
    assert config.name == "Friday # the second"  # quoted: kept whole


def test_a_bad_number_says_which_setting(tmp_path: Path):
    (tmp_path / "config.env").write_text("WALKIE_OPEN_LINE_S=twelve\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="WALKIE_OPEN_LINE_S"):
        Config.load({"WALKIE_HOME": str(tmp_path)})


def test_codex_typing_is_off_unless_asked(tmp_path: Path):
    assert Config.load({"WALKIE_HOME": str(tmp_path)}).codex_typing is False
    assert Config.load({"WALKIE_HOME": str(tmp_path), "WALKIE_CODEX_TYPING": "1"}).codex_typing is True


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_the_token_is_private_from_its_first_byte(tmp_path: Path):
    config = Config.load({"WALKIE_HOME": str(tmp_path / "w")})
    config.token()
    assert (tmp_path / "w" / "link.token").stat().st_mode & 0o077 == 0
    assert (tmp_path / "w").stat().st_mode & 0o077 == 0


def test_claude_is_found_inside_vs_code_when_not_on_path(tmp_path: Path, monkeypatch):
    exe = "claude.exe" if sys.platform == "win32" else "claude"
    bundled = tmp_path / ".vscode" / "extensions" / "anthropic.claude-code-2.1.400-x" / "resources" / "native-binary"
    bundled.mkdir(parents=True)
    (bundled / exe).write_text("", encoding="utf-8")
    monkeypatch.setattr("walkie.config.shutil.which", lambda name: None)
    monkeypatch.setattr("walkie.config.Path.home", lambda: tmp_path)
    assert Config.load({"WALKIE_HOME": str(tmp_path / "w")}).claude_exe() == str(bundled / exe)


def test_an_npm_cmd_shim_is_not_taken_for_claude(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("walkie.config.shutil.which", lambda name: str(tmp_path / "claude.cmd"))
    monkeypatch.setattr("walkie.config.Path.home", lambda: tmp_path)
    assert Config.load({"WALKIE_HOME": str(tmp_path / "w")}).claude_exe() is None


def test_quotes_and_blank_lines_in_the_file(tmp_path: Path):
    (tmp_path / "c.env").write_text("# a comment\n\nA='one two'\nB=x#y\n", encoding="utf-8")
    assert read_env_file(tmp_path / "c.env") == {"A": "one two", "B": "x#y"}


# --- speech-to-text: noise is not a failure ---

class FakeSocket:
    def __init__(self, messages):
        self.messages, self.sent = list(messages), []

    def send(self, text):
        self.sent.append(json.loads(text))

    def recv(self, timeout=None):
        if self.messages:
            return json.dumps(self.messages.pop(0))
        raise TimeoutError

    def close(self):
        pass


def scribe_with(messages) -> Scribe:
    socket = FakeSocket(messages)
    scribe = Scribe("key", language="en", keyterms=["x" * 60, *[f"term {i}" for i in range(40)]],
                    connect=lambda url, **kw: socket)
    scribe.url_seen = None
    return scribe


def test_scribe_tells_words_from_noise():
    import time

    noise = scribe_with([])
    noise.open()
    time.sleep(0.3)
    assert noise.heard() is False and noise.result() is None
    noise.close()
    words = scribe_with([{"message_type": "partial_transcript", "text": "tell the"},
                         {"message_type": "committed_transcript", "text": "tell the backend"}])
    words.open()
    time.sleep(0.6)
    assert words.heard() and words.result() == "tell the backend" and not words.failed
    words.close()


def test_scribe_keyterms_are_short_and_few():
    scribe = Scribe("key", keyterms=["x" * 60, *[f"term {i}" for i in range(40)]])
    assert len(scribe._keyterms) <= 20 and all(len(t) <= 40 for t in scribe._keyterms)


# --- the brain's wire: thinking level only where the model has it ---

@pytest.mark.parametrize("model,has", [("gemini-3.5-flash-lite", True), ("gemini-2.5-flash", False)])
def test_gemini_thinking_level_only_on_gemini_3(model, has):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [
            {"functionCall": {"name": "reply", "args": {"text": "hi"}}}]}}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    reply = Gemini(model, "key", client).call("S", [("user", "hi")], [Tool("reply", "say", {
        "type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]})], 5)
    assert reply.calls == [("reply", {"text": "hi"})]
    assert ("thinkingConfig" in seen["body"]["generationConfig"]) is has


# --- the command line ---

def test_doctor_speaks_json_for_agents(tmp_path: Path, monkeypatch, capsys):
    from walkie.__main__ import main

    monkeypatch.setenv("WALKIE_HOME", str(tmp_path / "w"))
    monkeypatch.setenv("WALKIE_CLAUDE", str(tmp_path / "no-claude"))
    main(["doctor", "--json"])
    checks = json.loads(capsys.readouterr().out)
    names = {c["check"] for c in checks}
    assert {"ElevenLabs key", "Brain", "Wake-word models", "Claude Code plugin", "VS Code bridge"} <= names
    assert all({"check", "ok", "detail", "optional"} <= set(c) for c in checks)
    assert next(c for c in checks if c["check"] == "ElevenLabs key")["ok"] is False


def test_doctor_warns_when_claude_code_is_too_old_for_the_plugin(tmp_path: Path, monkeypatch, capsys):
    # found live on 28.11: an old `claude` on PATH (2.1.138) next to a new one inside VS Code, and doctor said «ok»
    from walkie.__main__ import main

    class Done:  # every command doctor runs answers so: `claude --version`, and VS Code's `code` (not found)
        stdout, stderr, returncode = "2.1.138 (Claude Code)\n", "", 1

    monkeypatch.setenv("WALKIE_HOME", str(tmp_path / "w"))
    monkeypatch.setenv("WALKIE_CLAUDE", str(tmp_path / "claude.exe"))
    monkeypatch.setattr("walkie.__main__.subprocess.run", lambda *a, **k: Done())
    main(["doctor", "--json"])
    row = next(c for c in json.loads(capsys.readouterr().out) if c["check"] == "Claude Code")
    assert "2.1.138" in row["detail"] and "2.1.275" in row["detail"] and "plugin" in row["detail"]


def test_doctor_shows_a_broken_setting_instead_of_crashing(tmp_path: Path, monkeypatch, capsys):
    from walkie.__main__ import main

    (tmp_path / "config.env").write_text("WALKIE_PORT=abc\n", encoding="utf-8")
    monkeypatch.setenv("WALKIE_HOME", str(tmp_path))
    assert main(["doctor"]) == 1
    assert "WALKIE_PORT" in capsys.readouterr().out


def test_status_shows_closed_sessions_and_codex_threads(tmp_path: Path, monkeypatch, capsys):
    # the first command anyone tries — no keys, no audio. The review of 28.11: it crashed («'Session' object is not
    # iterable») on any machine with a session closed in the last two days or a Codex thread
    import os
    import time

    from walkie.__main__ import main

    claude, codex = tmp_path / "claude", tmp_path / "codex"
    project = claude / "projects" / "C--work-api"
    project.mkdir(parents=True)
    transcript = project / "11111111-1111-1111-1111-111111111111.jsonl"
    lines = [{"type": "user", "timestamp": "2026-11-28T02:00:00Z", "cwd": "/work/api",
              "message": {"role": "user", "content": "add pagination"}},
             {"type": "assistant", "timestamp": "2026-11-28T02:01:00Z",
              "message": {"content": [{"type": "text", "text": "Done."}], "stop_reason": "end_turn"}}]
    transcript.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    ten_hours_ago = time.time() - 10 * 3600  # not live any more, closed within the two days
    os.utime(transcript, (ten_hours_ago, ten_hours_ago))
    codex.mkdir()
    (codex / "session_index.jsonl").write_text(
        json.dumps({"id": "t-1", "thread_name": "Price update", "updated_at": "2026-11-28T03:00:00Z"}) + "\n",
        encoding="utf-8")
    for name, value in (("WALKIE_HOME", tmp_path / "w"), ("CLAUDE_CONFIG_DIR", claude), ("CODEX_HOME", codex)):
        monkeypatch.setenv(name, str(value))

    assert main(["status"]) == 0
    out = capsys.readouterr().out
    assert "«add pagination (closed)»" in out and "«Codex: Price update»" in out


def test_the_newest_claude_inside_vs_code_is_taken_by_its_number(tmp_path: Path, monkeypatch):
    exe = "claude.exe" if sys.platform == "win32" else "claude"
    for version in ("2.1.99", "2.1.332", "2.1.4"):  # as text «2.1.99» sorts last; as a version 2.1.332 is the newest
        bundled = tmp_path / ".vscode" / "extensions" / f"anthropic.claude-code-{version}-x" / "resources" / "native-binary"
        bundled.mkdir(parents=True)
        (bundled / exe).write_text("", encoding="utf-8")
    monkeypatch.setattr("walkie.config.shutil.which", lambda name: None)
    monkeypatch.setattr("walkie.config.Path.home", lambda: tmp_path)
    assert "claude-code-2.1.332-x" in Config.load({"WALKIE_HOME": str(tmp_path / "w")}).claude_exe()


def test_a_taken_port_is_said_plainly(tmp_path: Path, monkeypatch, capsys):
    import walkie.__main__ as cli

    def taken(config):
        raise OSError(98, "Address already in use")

    monkeypatch.setenv("WALKIE_HOME", str(tmp_path / "w"))
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setattr("walkie.wake.ensure_models", lambda folder, model, download=None: [])
    monkeypatch.setattr(cli, "build", taken)
    assert cli.main(["run"]) == 2
    assert "already running" in capsys.readouterr().out
