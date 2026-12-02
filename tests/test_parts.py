"""The smaller parts: settings, the speech-to-text's «heard anything», the command line."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from walkie.config import Config, ConfigError, claude_flags, claude_version, own_run_env, read_env_file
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


def test_a_stale_claude_code_gives_way_to_a_newer_one_in_vs_code(tmp_path: Path, monkeypatch):
    # the author's laptop, 02.12: the native install had stopped at 2.1.138 — no --safe-mode, so your own CLAUDE.md
    # would ride into walkie's brain — while VS Code's own was 2.1.334
    exe = "claude.exe" if sys.platform == "win32" else "claude"
    native = tmp_path / ".local" / "bin" / exe
    native.parent.mkdir(parents=True)
    native.write_text("", encoding="utf-8")
    bundled = tmp_path / ".vscode" / "extensions" / "anthropic.claude-code-2.1.334-x" / "resources" / "native-binary"
    bundled.mkdir(parents=True)
    (bundled / exe).write_text("", encoding="utf-8")
    monkeypatch.setattr("walkie.config.shutil.which", lambda name: str(native))
    monkeypatch.setattr("walkie.config.Path.home", lambda: tmp_path)
    said = {"--version": "2.1.138 (Claude Code)\n"}
    monkeypatch.setattr("walkie.config._asked", lambda exe, argument: said.get(argument, ""))
    home = {"WALKIE_HOME": str(tmp_path / "w")}
    assert Config.load(home).claude_exe() == str(bundled / exe)
    said["--version"] = "2.1.334 (Claude Code)\n"  # as new as VS Code's: the one on PATH, yours
    assert Config.load(home).claude_exe() == str(native)
    mine = str(tmp_path / "mine" / exe)  # WALKIE_CLAUDE over them all
    assert Config.load({**home, "WALKIE_CLAUDE": mine}).claude_exe() == mine


HELP_NEW = ("Options:\n"
            "  --disable-slash-commands              Disable all skills and commands\n"
            "  --effort <level>                      Effort level for the current session\n"
            "  --safe-mode                           Start with all customizations\n"
            "                                        disabled\n"
            "  --tools <tools...>                    Built-in tools to make available: \"\" for\n"
            "                                        none; unless --tools names\n")
HELP_OLD = ("Options:\n"
            "  --effort <level>                      Effort level for the current session\n"
            "  --print                               Print the response (see also --safe-mode\n"
            "                                        --disable-slash-commands)\n")


def test_the_flags_of_a_claude_code_are_read_from_its_own_option_lines(monkeypatch):
    # (Claude Code 2.1.334 and 2.1.138, as their --help shows them): a flag named inside another option's text is not
    # one it has
    monkeypatch.setattr("walkie.config._asked", lambda exe, argument: HELP_NEW if "new" in exe else HELP_OLD)
    assert claude_flags("C:/new/claude.exe") == {"--safe-mode", "--disable-slash-commands", "--effort"}
    assert claude_flags("C:/old/claude.exe") == {"--effort"}


def test_a_claude_code_is_asked_once_per_file_and_again_after_a_failure(tmp_path: Path, monkeypatch):
    exe = tmp_path / "claude.exe"
    exe.write_text("2.1.334", encoding="utf-8")
    runs = []

    def run(command, **options):
        runs.append((command, options))
        if failing:
            raise subprocess.TimeoutExpired(command, options.get("timeout"))
        return subprocess.CompletedProcess(command, 0, stdout="2.1.334 (Claude Code)\n" if command[1] == "--version"
                                           else HELP_NEW, stderr="")
    monkeypatch.setattr("walkie.config.subprocess.run", run)
    failing = True
    assert claude_flags(str(exe)) == frozenset() and claude_version(str(exe)) == ()  # can't be asked: nothing claimed
    failing = False
    assert claude_flags(str(exe)) == {"--safe-mode", "--disable-slash-commands", "--effort"}  # asked again
    assert claude_version(str(exe)) == (2, 1, 334) == claude_version(str(exe))
    assert len(runs) == 4  # each question once, now that it answered
    command, options = runs[-1]
    assert command == [str(exe), "--version"] and options["env"]["WALKIE_LINK"] == "0" and options["timeout"]
    exe.write_text("2.1.335, updated", encoding="utf-8")  # another file now: asked again
    claude_version(str(exe))
    assert len(runs) == 5


def test_walkies_own_claude_code_runs_carry_only_how_to_sign_in_with_your_subscription():
    # walkie started from a Claude Code session's terminal inherits that session's variables (its plugins, its
    # effort, its port); an API key would bill you per token instead of your subscription. What says how to sign in
    # with your subscription, and where Git Bash is, goes on
    env = own_run_env({"PATH": "p", "CLAUDECODE": "1", "CLAUDE_CODE_ENTRYPOINT": "claude-vscode",
                       "CLAUDE_CODE_PLUGIN_DIRS": "x", "CLAUDE_EFFORT": "max", "CLAUDE_CODE_SSE_PORT": "1234",
                       "ANTHROPIC_API_KEY": "sk", "ANTHROPIC_AUTH_TOKEN": "t", "CLAUDE_CODE_USE_BEDROCK": "1",
                       "CLAUDE_CONFIG_DIR": "c", "CLAUDE_CODE_OAUTH_TOKEN": "o", "CLAUDE_CODE_GIT_BASH_PATH": "b"})
    assert env == {"PATH": "p", "CLAUDE_CONFIG_DIR": "c", "CLAUDE_CODE_OAUTH_TOKEN": "o",
                   "CLAUDE_CODE_GIT_BASH_PATH": "b", "WALKIE_LINK": "0"}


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


# --- the speaker: how much of a phrase has gone out (what you heard when your voice cut it) ---

def test_the_speaker_counts_the_sound_it_has_played(monkeypatch):
    import types

    from walkie.audio import Speaker

    class Device:
        def __init__(self, **options):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *error):
            return False

        def write(self, data):
            if len(written) == talk_after[0]:  # this much gone out: you speak
                speaker.cut()
            written.append(len(data))

        def abort(self):
            pass

    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(RawOutputStream=Device))
    written: list[int] = []
    talk_after = [3]
    speaker = Speaker()
    assert speaker.play([b"\x00\x00" * 16_000]) is False  # a second of sound, cut
    assert speaker.played_s == pytest.approx(0.4)  # the fourth 0.1 s was written as the cut came
    written.clear()
    talk_after[0] = None
    assert speaker.play([b"\x00\x00" * 8_000, b"\x00\x00" * 8_000]) is True
    assert speaker.played_s == pytest.approx(1.0)  # each phrase counted from its own start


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
    brain = next(c for c in checks if c["check"] == "Brain")["detail"]
    assert "Claude Code" in brain and "Gemini" not in brain  # walkie thinks on Claude Code alone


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
    monkeypatch.setenv("WALKIE_CLAUDE", str(tmp_path / "claude.exe"))
    monkeypatch.setattr("walkie.wake.ensure_models", lambda folder, model, download=None: [])
    monkeypatch.setattr(cli, "build", taken)
    assert cli.main(["run"]) == 2
    assert "already running" in capsys.readouterr().out


def test_run_needs_claude_code_and_the_elevenlabs_key_alone(tmp_path: Path, monkeypatch, capsys):
    import walkie.__main__ as cli

    monkeypatch.setenv("WALKIE_HOME", str(tmp_path / "w"))
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "WALKIE_LLM_URL", "WALKIE_LLM_MODEL", "WALKIE_CLAUDE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("walkie.config.Config.claude_exe", lambda self: None)
    assert cli.main(["run"]) == 2
    out = capsys.readouterr().out
    assert "Claude Code" in out and "GEMINI" not in out
