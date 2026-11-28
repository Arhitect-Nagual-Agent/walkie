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


def test_doctor_shows_a_broken_setting_instead_of_crashing(tmp_path: Path, monkeypatch, capsys):
    from walkie.__main__ import main

    (tmp_path / "config.env").write_text("WALKIE_PORT=abc\n", encoding="utf-8")
    monkeypatch.setenv("WALKIE_HOME", str(tmp_path))
    assert main(["doctor"]) == 1
    assert "WALKIE_PORT" in capsys.readouterr().out
