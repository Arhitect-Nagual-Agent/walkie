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
# what walkie's brain can't run without — both Claude Codes of 02.12 (2.1.138, 2.1.334) list them all
BRAIN_FLAGS = ("--input-format", "--output-format", "--include-partial-messages", "--tools", "--strict-mcp-config",
               "--setting-sources", "--no-session-persistence")
HELP_FULL = "Options:\n" + "".join(f"  {flag} <value>   what it does\n"
                                   for flag in (*BRAIN_FLAGS, "--safe-mode", "--disable-slash-commands", "--effort"))
SIGNED_IN = {"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": "max", "apiProvider": "firstParty",
             "email": "someone@example.com", "orgId": "org-0f3a9c", "orgName": "Someone Org"}


def fake_claude(monkeypatch, tmp_path: Path, version: str = "2.1.334", help_text: str = HELP_FULL,
                login: dict | None = None) -> Path:
    """A Claude Code for the command line to find (WALKIE_CLAUDE): its --version, its --help, and what `claude auth
    status --json` says; nothing else on PATH, and VS Code's `code` doesn't answer."""
    exe = tmp_path / ("claude.exe" if sys.platform == "win32" else "claude")
    exe.write_text("", encoding="utf-8")
    monkeypatch.setenv("WALKIE_CLAUDE", str(exe))
    monkeypatch.setattr("walkie.config._asked", lambda exe, argument: {"--version": f"{version} (Claude Code)\n",
                                                                       "--help": help_text}[argument])
    monkeypatch.setattr("walkie.config.shutil.which", lambda name: None)
    said = SIGNED_IN if login is None else login

    def run(command, **options):
        if command[1:] == ["auth", "status", "--json"]:
            return subprocess.CompletedProcess(command, 0 if said.get("loggedIn") else 1, stdout=json.dumps(said),
                                               stderr="")
        return subprocess.CompletedProcess(command, 1, stdout="", stderr="")
    monkeypatch.setattr("walkie.config.subprocess.run", run)
    return exe


def test_the_flags_of_a_claude_code_are_read_from_its_own_option_lines(monkeypatch):
    # (Claude Code 2.1.334 and 2.1.138, as their --help shows them): a flag named inside another option's text is not
    # one it has
    monkeypatch.setattr("walkie.config._asked", lambda exe, argument: HELP_NEW if "new" in exe else HELP_OLD)
    assert claude_flags("C:/new/claude.exe") == {"--safe-mode", "--disable-slash-commands", "--effort", "--tools"}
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
    assert claude_flags(str(exe)) == {"--safe-mode", "--disable-slash-commands", "--effort", "--tools"}  # asked again
    assert claude_version(str(exe)) == (2, 1, 334) == claude_version(str(exe))
    assert len(runs) == 4  # each question once, now that it answered
    command, options = runs[-1]
    assert command == [str(exe), "--version"] and options["env"]["WALKIE_LINK"] == "0" and options["timeout"]
    exe.write_text("2.1.335, updated", encoding="utf-8")  # another file now: asked again
    claude_version(str(exe))
    assert len(runs) == 5


def test_walkies_own_claude_code_runs_carry_only_how_to_sign_in_with_your_subscription():
    # walkie started from a Claude Code session's terminal inherits that session's variables (its plugins, its
    # effort, its port, what its settings.json put into its environment); an API key would bill you per token instead
    # of your subscription, a gateway's address would get your subscription's sign-in, a model name would put another
    # model under «opus» (the review of 02.12). What says how to sign in with your subscription and where Git Bash
    # is goes on, and what is yours: the proxy, its certificates, the telemetry you turned off
    env = own_run_env({"PATH": "p", "CLAUDECODE": "1", "CLAUDE_CODE_ENTRYPOINT": "claude-vscode",
                       "CLAUDE_CODE_PLUGIN_DIRS": "x", "CLAUDE_EFFORT": "max", "CLAUDE_CODE_SSE_PORT": "1234",
                       "ANTHROPIC_API_KEY": "sk", "ANTHROPIC_AUTH_TOKEN": "t", "CLAUDE_CODE_USE_BEDROCK": "1",
                       "ANTHROPIC_BASE_URL": "https://gateway.example", "ANTHROPIC_CUSTOM_HEADERS": "X-Team: a",
                       "ANTHROPIC_DEFAULT_OPUS_MODEL": "other", "ANTHROPIC_MODEL": "other",
                       "MAX_THINKING_TOKENS": "31999", "DISABLE_PROMPT_CACHING": "1", "DISABLE_PROMPT_CACHING_OPUS": "1",
                       "HTTPS_PROXY": "http://proxy:3128", "NODE_EXTRA_CA_CERTS": "ca.pem", "DISABLE_TELEMETRY": "1",
                       "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                       "CLAUDE_CONFIG_DIR": "c", "CLAUDE_CODE_OAUTH_TOKEN": "o", "CLAUDE_CODE_GIT_BASH_PATH": "b"})
    assert env == {"PATH": "p", "HTTPS_PROXY": "http://proxy:3128", "NODE_EXTRA_CA_CERTS": "ca.pem",
                   "DISABLE_TELEMETRY": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "CLAUDE_CONFIG_DIR": "c",
                   "CLAUDE_CODE_OAUTH_TOKEN": "o", "CLAUDE_CODE_GIT_BASH_PATH": "b", "WALKIE_LINK": "0"}


def test_how_claude_code_is_signed_in_is_read_without_who_you_are(monkeypatch):
    # `claude auth status --json` (2.1.138 and 2.1.334, 02.12) tells your e-mail and organization too: none of it is
    # kept. Signed out, it says so and exits 1; asked as walkie's brain runs — without an API key
    from walkie.config import claude_login

    runs = []

    def run(command, **options):
        runs.append((command, options))
        return subprocess.CompletedProcess(command, answer[0], stdout=answer[1], stderr="")
    monkeypatch.setattr("walkie.config.subprocess.run", run)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk")
    answer = (0, json.dumps(SIGNED_IN))
    assert claude_login("C:/claude.exe") == {"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": "max"}
    command, options = runs[-1]
    assert command == ["C:/claude.exe", "auth", "status", "--json"] and options["timeout"]
    assert "ANTHROPIC_API_KEY" not in options["env"] and options["env"]["WALKIE_LINK"] == "0"
    answer = (1, json.dumps({"loggedIn": False, "authMethod": "none", "apiProvider": "firstParty"}))
    assert claude_login("C:/claude.exe") == {"loggedIn": False, "authMethod": "none", "subscriptionType": ""}
    answer = (1, "error: unknown command 'auth'")  # a Claude Code that can't say
    assert claude_login("C:/claude.exe") is None


def test_the_brains_model_is_a_setting(tmp_path: Path):
    assert Config.load({"WALKIE_HOME": str(tmp_path)}).brain_model == "opus"
    assert Config.load({"WALKIE_HOME": str(tmp_path), "WALKIE_BRAIN_MODEL": "sonnet"}).brain_model == "sonnet"


def test_the_old_brains_keys_left_in_your_file_are_named(tmp_path: Path):
    # 0.1.x thought with Gemini or an OpenAI-compatible endpoint: an upgrade keeps your file, and walkie names the keys
    # in it that it no longer reads — not those of your environment, which other programs may use
    (tmp_path / "config.env").write_text("ELEVENLABS_API_KEY=el\nGEMINI_API_KEY=gm\nWALKIE_LLM_URL=https://x\n"
                                         "WALKIE_SPARE_KEY=\n", encoding="utf-8")
    config = Config.load({"WALKIE_HOME": str(tmp_path), "GOOGLE_API_KEY": "for-something-else"})
    assert config.retired == ("GEMINI_API_KEY", "WALKIE_LLM_URL") and config.elevenlabs_key == "el"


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


def test_scribe_tells_the_language_it_heard():
    import time

    socket = FakeSocket([{"message_type": "partial_transcript", "text": "simamisha", "language_code": None},
                         {"message_type": "partial_transcript", "text": "simamisha backend sasa", "language_code": "swa"},
                         {"message_type": "committed_transcript", "text": "simamisha backend sasa"}])
    seen = []
    scribe = Scribe("key", language="", connect=lambda url, **kw: seen.append(url) or socket)
    scribe.open()
    time.sleep(0.6)
    assert scribe.result() == "simamisha backend sasa" and scribe.language == "swa"
    assert "include_language_detection=true" in seen[0]
    scribe.close()
    told = Scribe("key", language="es", connect=lambda url, **kw: FakeSocket([]))
    assert told.language == "es"  # nothing heard yet: the language you set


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
    assert main(["doctor", "--json"]) == 1
    checks = json.loads(capsys.readouterr().out)
    names = {c["check"] for c in checks}
    assert {"ElevenLabs key", "Claude Code", "Claude subscription", "Wake-word models", "Claude Code plugin",
            "VS Code bridge"} <= names
    assert all({"check", "ok", "detail", "optional"} <= set(c) for c in checks)
    assert next(c for c in checks if c["check"] == "ElevenLabs key")["ok"] is False
    claude = next(c for c in checks if c["check"] == "Claude Code")
    assert claude["ok"] is False and "WALKIE_CLAUDE" in claude["detail"]  # set to a file that isn't there
    assert not any("gemini" in c["detail"].lower() for c in checks)  # walkie thinks on Claude Code alone


def doctor_rows(main, capsys) -> dict:
    main(["doctor", "--json"])
    return {row["check"]: row for row in json.loads(capsys.readouterr().out)}


def test_doctor_checks_claude_code_and_your_subscription_and_never_shows_who_you_are(tmp_path: Path, monkeypatch,
                                                                                     capsys):
    from walkie.__main__ import main

    monkeypatch.setenv("WALKIE_HOME", str(tmp_path / "w"))
    fake_claude(monkeypatch, tmp_path)
    main(["doctor", "--json"])
    out = capsys.readouterr().out
    rows = {row["check"]: row for row in json.loads(out)}
    assert rows["Claude Code"]["ok"] and "2.1.334" in rows["Claude Code"]["detail"]
    plan = rows["Claude subscription"]
    assert plan["ok"] and "max" in plan["detail"] and "opus" in plan["detail"]  # the plan, and the brain's model on it
    main(["doctor"])
    out += capsys.readouterr().out
    assert not any(who in out for who in ("someone@example.com", "org-0f3a9c", "Someone Org"))


@pytest.mark.parametrize("login, ok, said", [
    ({"loggedIn": False, "authMethod": "none"}, False, "claude auth login"),
    ({"loggedIn": True, "authMethod": "api_key"}, False, "per token"),  # it would bill the brain, not your plan
    ({"loggedIn": True, "authMethod": "oauth_token"}, True, "setup-token"),  # CLAUDE_CODE_OAUTH_TOKEN: your plan
])
def test_doctor_says_how_claude_code_is_signed_in(tmp_path: Path, monkeypatch, capsys, login, ok, said):
    from walkie.__main__ import main

    monkeypatch.setenv("WALKIE_HOME", str(tmp_path / "w"))
    fake_claude(monkeypatch, tmp_path, login=login)
    row = doctor_rows(main, capsys)["Claude subscription"]
    assert row["ok"] is ok and said in row["detail"]


def test_doctor_tells_a_claude_code_too_old_for_the_brain(tmp_path: Path, monkeypatch, capsys):
    from walkie.__main__ import main

    monkeypatch.setenv("WALKIE_HOME", str(tmp_path / "w"))
    fake_claude(monkeypatch, tmp_path, version="1.0.30",
                help_text=HELP_FULL.replace("--include-partial-messages", "--partial"))
    row = doctor_rows(main, capsys)["Claude Code"]
    assert row["ok"] is False and "--include-partial-messages" in row["detail"] and "claude update" in row["detail"]
    fake_claude(monkeypatch, tmp_path, version="2.1.300", help_text=HELP_FULL.replace("--safe-mode", "--other"))
    row = doctor_rows(main, capsys)["Claude Code"]  # it runs the brain, with your own CLAUDE.md and memory in it
    assert row["ok"] is True and "--safe-mode" in row["detail"] and "CLAUDE.md" in row["detail"]
    fake_claude(monkeypatch, tmp_path, version="2.1.400",
                help_text=HELP_FULL.replace("--include-partial-messages", "--partial"))
    row = doctor_rows(main, capsys)["Claude Code"]  # newer than walkie was tested with: it may only hide the flag
    assert row["ok"] is True and "--include-partial-messages" in row["detail"] and "2.1.334" in row["detail"]


def test_doctor_warns_when_claude_code_is_too_old_for_the_plugin(tmp_path: Path, monkeypatch, capsys):
    # found live on 28.11: an old `claude` on PATH (2.1.138) next to a new one inside VS Code, and doctor said «ok»
    from walkie.__main__ import main

    monkeypatch.setenv("WALKIE_HOME", str(tmp_path / "w"))
    fake_claude(monkeypatch, tmp_path, version="2.1.138")
    row = doctor_rows(main, capsys)["Claude Code"]
    assert "2.1.138" in row["detail"] and "2.1.275" in row["detail"] and "plugin" in row["detail"]


def test_doctor_names_an_older_claude_on_your_path_whose_sessions_miss_the_plugin(tmp_path: Path, monkeypatch, capsys):
    # the author's laptop, 02.12: walkie takes VS Code's 2.1.334, while `claude` in a terminal is the native 2.1.138,
    # and the sessions started with it don't load walkie's plugin
    from walkie.__main__ import main

    monkeypatch.setenv("WALKIE_HOME", str(tmp_path / "w"))
    exe = fake_claude(monkeypatch, tmp_path)
    native = tmp_path / "native" / exe.name
    native.parent.mkdir()
    native.write_text("", encoding="utf-8")
    versions = {str(exe): "2.1.334", str(native): "2.1.138"}
    monkeypatch.setattr("walkie.config._asked", lambda claude, argument: HELP_FULL if argument == "--help"
                        else f"{versions[claude]} (Claude Code)\n")
    monkeypatch.setattr("walkie.config.shutil.which", lambda name: str(native) if name == "claude" else None)
    row = doctor_rows(main, capsys)["Claude Code"]
    assert row["ok"] and "2.1.334" in row["detail"] and "2.1.138" in row["detail"] and "plugin" in row["detail"]


def test_doctor_names_the_old_brains_keys_still_in_your_file(tmp_path: Path, monkeypatch, capsys):
    from walkie.__main__ import main

    home = tmp_path / "w"
    home.mkdir()
    (home / "config.env").write_text("ELEVENLABS_API_KEY=el\nGEMINI_API_KEY=gm-secret-456\n", encoding="utf-8")
    monkeypatch.setenv("WALKIE_HOME", str(home))
    fake_claude(monkeypatch, tmp_path)
    row = doctor_rows(main, capsys)["Old settings"]
    assert row["optional"] and "GEMINI_API_KEY" in row["detail"] and "secret" not in row["detail"]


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
    fake_claude(monkeypatch, tmp_path)
    monkeypatch.setattr("walkie.wake.ensure_models", lambda folder, model, download=None: [])
    monkeypatch.setattr(cli, "build", taken)
    assert cli.main(["run"]) == 2
    assert "already running" in capsys.readouterr().out


@pytest.mark.parametrize("help_text, login, said", [
    (HELP_FULL.replace("--include-partial-messages", "--partial"), SIGNED_IN, "claude update"),
    (HELP_FULL, {"loggedIn": False, "authMethod": "none"}, "claude auth login"),
])
def test_run_says_why_a_claude_code_cant_carry_the_brain(tmp_path: Path, monkeypatch, capsys, help_text, login, said):
    # rather than start and answer every phrase with «my brain isn't answering»
    import walkie.__main__ as cli

    monkeypatch.setenv("WALKIE_HOME", str(tmp_path / "w"))
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    fake_claude(monkeypatch, tmp_path, help_text=help_text, login=login)
    monkeypatch.setattr("walkie.wake.ensure_models", lambda folder, model, download=None: [])
    monkeypatch.setattr(cli, "build", lambda config: pytest.fail("started"))
    assert cli.main(["run"]) == 2
    assert said in capsys.readouterr().out


def test_run_starts_when_claude_code_cant_be_asked(tmp_path: Path, monkeypatch, capsys):
    # a --help or `auth status` that doesn't answer proves nothing wrong: walkie starts, and its log says what failed
    import walkie.__main__ as cli

    def taken(config):
        raise OSError(98, "Address already in use")

    monkeypatch.setenv("WALKIE_HOME", str(tmp_path / "w"))
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    fake_claude(monkeypatch, tmp_path, help_text="")
    monkeypatch.setattr("walkie.config.subprocess.run", lambda *a, **k: (_ for _ in ()).throw(OSError("no")))
    monkeypatch.setattr("walkie.wake.ensure_models", lambda folder, model, download=None: [])
    monkeypatch.setattr(cli, "build", taken)
    assert cli.main(["run"]) == 2
    assert "already running" in capsys.readouterr().out  # it got as far as starting


@pytest.mark.parametrize("version, help_text, login, said", [
    # signed in with a Console account, the brain is billed per token (the review of 02.12): said. Not refused:
    # `auth status` also sees an apiKeyHelper of your settings, which walkie's brain doesn't load
    ("2.1.334", HELP_FULL, {"loggedIn": True, "authMethod": "api_key"}, "billed per token"),
    # newer than walkie was tested with, it may only hide a flag from its --help (2.1.334 hides --system-prompt-file):
    # no `claude update` would help
    ("2.1.400", HELP_FULL.replace("--include-partial-messages", "--partial"), SIGNED_IN, "--include-partial-messages"),
])
def test_run_warns_and_starts_when_what_claude_code_says_may_be_wrong(tmp_path: Path, monkeypatch, capsys, version,
                                                                       help_text, login, said):
    import walkie.__main__ as cli

    def taken(config):
        raise OSError(98, "Address already in use")

    monkeypatch.setenv("WALKIE_HOME", str(tmp_path / "w"))
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    fake_claude(monkeypatch, tmp_path, version=version, help_text=help_text, login=login)
    monkeypatch.setattr("walkie.wake.ensure_models", lambda folder, model, download=None: [])
    monkeypatch.setattr(cli, "build", taken)
    assert cli.main(["run"]) == 2
    out = capsys.readouterr().out
    assert said in out and "already running" in out  # said, and it got as far as starting


def test_an_npm_cmd_shim_set_in_walkie_claude_is_refused(tmp_path: Path, monkeypatch, capsys):
    # the review of 02.12: WALKIE_CLAUDE=…\claude.cmd passed `run` and doctor, and the brain ran through cmd.exe —
    # which re-parses its command line, and whose kill leaves the Claude Code it started running
    import walkie.__main__ as cli

    shim = tmp_path / "npm" / "claude.cmd"
    shim.parent.mkdir()
    shim.write_text("@node claude.js %*\n", encoding="utf-8")
    ran = []

    def run(command, **options):
        ran.append(command)
        return subprocess.CompletedProcess(command, 1, stdout="", stderr="")
    monkeypatch.setenv("WALKIE_HOME", str(tmp_path / "w"))
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    monkeypatch.setenv("WALKIE_CLAUDE", str(shim))
    monkeypatch.setattr("walkie.config.subprocess.run", run)
    monkeypatch.setattr("walkie.wake.ensure_models", lambda folder, model, download=None: [])
    monkeypatch.setattr(cli, "build", lambda config: pytest.fail("started"))
    rows = doctor_rows(cli.main, capsys)
    claude = rows["Claude Code"]
    assert claude["ok"] is False and "claude.cmd" in claude["detail"] and "claude install" in claude["detail"]
    assert rows["Claude subscription"]["ok"] is False
    assert cli.main(["run"]) == 2
    out = capsys.readouterr().out
    assert "claude.cmd" in out and "claude install" in out
    assert not any(str(shim) in command for command in ran)  # never run, not even to ask its version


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


# --- 0.3.0, batch 4: «think on Sonnet» — the brain's model chosen by voice, kept for walkie's next start ---

def test_the_brains_model_chosen_by_voice_is_kept_until_the_setting_changes(tmp_path):
    from walkie.config import choose_brain, chosen_brain
    assert chosen_brain(tmp_path, "opus") == "opus"  # nothing chosen
    choose_brain(tmp_path, "sonnet", "opus")
    assert chosen_brain(tmp_path, "opus") == "sonnet"
    assert chosen_brain(tmp_path, "haiku") == "haiku"  # WALKIE_BRAIN_MODEL changed since: the newer word wins
    (tmp_path / "brain.json").write_text('{"model": "gpt", "over": "opus"}', encoding="utf-8")
    assert chosen_brain(tmp_path, "opus") == "opus"  # no model walkie's brain is moved to by voice
    (tmp_path / "brain.json").write_text('{"model": "haiku", "over": "opus"}', encoding="utf-8-sig")  # PowerShell
    # 5.1 writes a byte-order mark, and json refuses one
    assert chosen_brain(tmp_path, "opus") == "haiku"
    (tmp_path / "brain.json").write_text("not json", encoding="utf-8")
    assert chosen_brain(tmp_path, "opus") == "opus"


def built(monkeypatch, environ: dict):
    """walkie wired as `walkie run` wires it — with no microphone, port or voice: only how its parts are joined."""
    import types

    import walkie.__main__ as cli

    part = lambda *a, **k: types.SimpleNamespace(asks={}, sessions=list, tags=False, stream=None)  # noqa: E731
    for name in ("walkie.audio.Mic", "walkie.audio.Speaker", "walkie.wake.WakeWord", "walkie.link.Link",
                 "walkie.tts.make_voice"):
        monkeypatch.setattr(name, part)
    radio, link = cli.build(Config.load(environ))
    assert (link.on_state, link.on_stop) == (radio.state, radio.stop)  # `walkie status` and `walkie stop` reach it
    return radio


def test_walkie_starts_its_brain_on_the_model_chosen_by_voice_and_doctor_says_it(tmp_path, monkeypatch, capsys):
    import walkie.__main__ as cli
    from walkie.config import choose_brain

    home = tmp_path / "w"
    choose_brain(home, "sonnet", "opus")
    radio = built(monkeypatch, {"WALKIE_HOME": str(home)})
    live = radio.brain._model
    assert live.name == "claude-sonnet" and radio.brain._usual == "opus"
    assert radio.senior._effort == "medium"  # WALKIE_SENIOR_EFFORT's default reaches the senior
    assert radio.hands.errands._path == home / "errands.json"  # what you asked each session, kept in walkie's folder
    assert radio.teller._workdir == home / "teller"  # a finished turn retold by a Claude Code of its own
    assert radio.speaks == "en"  # WALKIE_LANGUAGE: walkie's own words in it until a phrase is heard in another
    radio.brain._keep("haiku")  # what «think on Haiku» keeps: over the setting of now
    assert json.loads((home / "brain.json").read_text(encoding="utf-8")) == {"model": "haiku", "over": "opus"}
    monkeypatch.setenv("WALKIE_HOME", str(home))
    fake_claude(monkeypatch, tmp_path)
    assert "walkie's brain is haiku" in doctor_rows(cli.main, capsys)["Claude subscription"]["detail"]


# --- 0.3.0, batch 4: the diary — off unless you turn it on (WALKIE_DIARY=1) ---

def test_walkie_keeps_a_diary_only_when_you_turn_it_on_and_doctor_says_which(tmp_path, monkeypatch, capsys):
    import walkie.__main__ as cli

    assert Config.load({"WALKIE_HOME": str(tmp_path)}).diary is False
    assert built(monkeypatch, {"WALKIE_HOME": str(tmp_path)}).brain._diary is None
    diary = built(monkeypatch, {"WALKIE_HOME": str(tmp_path), "WALKIE_DIARY": "1", "WALKIE_NAME": "Friday"}).brain._diary
    assert diary.folder == tmp_path / "diary" and diary._name == "Friday"
    monkeypatch.setenv("WALKIE_HOME", str(tmp_path))
    fake_claude(monkeypatch, tmp_path)
    row = doctor_rows(cli.main, capsys)["Diary"]
    assert row["optional"] and not row["ok"] and "WALKIE_DIARY=1" in row["detail"]
    monkeypatch.setenv("WALKIE_DIARY", "1")
    row = doctor_rows(cli.main, capsys)["Diary"]
    assert row["ok"] and str(tmp_path / "diary") in row["detail"]


def test_the_senior_thinks_at_medium_effort_unless_set():
    assert Config.load({"WALKIE_HOME": "x"}).senior_effort == "medium"
    assert Config.load({"WALKIE_HOME": "x", "WALKIE_SENIOR_EFFORT": "high"}).senior_effort == "high"


# --- 0.3.0: `walkie status` and `walkie stop` reach the walkie that runs ---

def test_walkie_status_and_stop_reach_the_walkie_that_runs(tmp_path, monkeypatch, capsys):
    import threading

    from walkie.__main__ import main
    from walkie.link import Link

    home = tmp_path / "w"
    home.mkdir()
    token = "t" * 64
    (home / "link.token").write_text(token, encoding="utf-8")
    server = Link(0, token)
    server.start()
    (home / "link.port").write_text(str(server.port), encoding="utf-8")
    stopped = threading.Event()
    server.on_state = lambda: {"sessions": 2, "files": False, "brain": "claude-sonnet", "quiet_min": 0}
    server.on_stop = stopped.set
    monkeypatch.setenv("WALKIE_HOME", str(home))
    monkeypatch.setenv("WALKIE_WATCH", "claude")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))  # no sessions of yours in the digest
    try:
        assert main(["status"]) == 0
        assert capsys.readouterr().out.splitlines()[0] == ("walkie is running: 2 live sessions, the brain on "
                                                           "claude-sonnet, file access off.")
        assert main(["stop"]) == 0 and stopped.wait(2)
        assert "stopping" in capsys.readouterr().out
    finally:
        server.stop()
    assert main(["stop"]) == 0 and "isn't running" in capsys.readouterr().out
    main(["status"])
    assert capsys.readouterr().out.splitlines()[0] == "walkie is not running."

