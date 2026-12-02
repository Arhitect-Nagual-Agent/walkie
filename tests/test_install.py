"""Setting walkie up touches files that are not its own — Claude Code's settings — and writes files that hold keys.
Nothing of the user's may be lost, and nothing private may become readable to others on the way."""
import json
import os
import stat
import sys
from pathlib import Path

import pytest

from walkie import install

FOLDER = "/home/u/.walkie/plugin/walkie-link"


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_the_plugin_folder_is_named_and_everything_else_stays(tmp_path: Path):
    settings = tmp_path / "settings.json"
    settings.write_text('﻿' + json.dumps({"env": {"A": "1", install.VARIABLE: "/other"}, "model": "opus"}),
                        encoding="utf-8")  # a BOM, as Notepad leaves
    backup = install.write_settings(settings, FOLDER, on=True)
    now = json.loads(settings.read_text(encoding="utf-8"))
    assert now == {"env": {"A": "1", install.VARIABLE: os.pathsep.join(["/other", FOLDER])}, "model": "opus"}
    assert backup is not None and json.loads(backup.read_text(encoding="utf-8-sig"))["env"][install.VARIABLE] == "/other"
    assert install.write_settings(settings, FOLDER, on=True) is None  # named already: nothing written, no backup


def test_taking_the_plugin_out_leaves_the_settings_as_they_were(tmp_path: Path):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"env": {"A": "1"}}), encoding="utf-8")
    install.write_settings(settings, FOLDER, on=True)
    install.write_settings(settings, FOLDER, on=False)
    assert json.loads(settings.read_text(encoding="utf-8")) == {"env": {"A": "1"}}


def test_settings_that_are_not_an_object_are_not_touched(tmp_path: Path):
    settings = tmp_path / "settings.json"
    settings.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ValueError):
        install.write_settings(settings, FOLDER, on=True)
    assert settings.read_text(encoding="utf-8") == "[1, 2]"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_private_settings_stay_private_and_so_does_their_backup(tmp_path: Path):
    # settings.json may hold keys in its «env»; the review of 28.11: rewritten, it came back with the default mode
    # (0644), and so did the backup next to it
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"env": {"ANTHROPIC_API_KEY": "k"}}), encoding="utf-8")
    settings.chmod(0o600)
    backup = install.write_settings(settings, FOLDER, on=True)
    assert mode(settings) == 0o600 and mode(backup) == 0o600


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_new_settings_are_private(tmp_path: Path):
    settings = tmp_path / "claude" / "settings.json"
    install.write_settings(settings, FOLDER, on=True)
    assert mode(settings) == 0o600


def setup_home(tmp_path: Path, monkeypatch) -> Path:
    home = tmp_path / "w"
    monkeypatch.setenv("WALKIE_HOME", str(home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    monkeypatch.setattr("walkie.wake.ensure_models", lambda folder, model, download=None: [])
    return home


def test_setup_asks_for_the_elevenlabs_key_alone_and_never_shows_it(tmp_path: Path, monkeypatch, capsys):
    # one line to install, then `walkie setup` answers the rest: nobody has to open a file to paste a key. The brain
    # is Claude Code on your Claude subscription: no other key is asked for, and the file names none
    from walkie.__main__ import main
    from walkie.config import read_env_file

    home = setup_home(tmp_path, monkeypatch)
    asked = []
    monkeypatch.setattr("walkie.__main__._interactive", lambda: True)
    monkeypatch.setattr("walkie.__main__.getpass.getpass", lambda prompt="": asked.append(prompt) or "el-secret-123")
    assert main(["setup", "--no-plugin", "--no-bridge"]) == 0
    assert len(asked) == 1 and "ElevenLabs" in asked[0]
    assert read_env_file(home / "config.env")["ELEVENLABS_API_KEY"] == "el-secret-123"
    text = (home / "config.env").read_text(encoding="utf-8")
    assert "# ElevenLabs: speech-to-text" in text and text.count("ELEVENLABS_API_KEY=") == 1  # put in place, not appended
    assert not any(old in text for old in ("GEMINI", "GOOGLE", "WALKIE_LLM", "WALKIE_SPARE"))
    out = capsys.readouterr().out
    assert "secret" not in out and "config.env" in out


def test_setup_asks_nothing_of_an_agent_or_for_a_key_already_there(tmp_path: Path, monkeypatch):
    from walkie.__main__ import main

    home = setup_home(tmp_path, monkeypatch)
    monkeypatch.setattr("walkie.__main__._interactive", lambda: False)  # an agent's shell: it writes the file itself
    monkeypatch.setattr("walkie.__main__.getpass.getpass", lambda prompt="": pytest.fail("asked an agent"))
    assert main(["setup", "--no-plugin", "--no-bridge"]) == 0
    monkeypatch.setenv("ELEVENLABS_API_KEY", "from-env")
    monkeypatch.setattr("walkie.__main__._interactive", lambda: True)
    assert main(["setup", "--no-plugin", "--no-bridge"]) == 0  # the key known: nothing asked
    assert "from-env" not in (home / "config.env").read_text(encoding="utf-8")


def test_an_empty_answer_skips_the_key(tmp_path: Path, monkeypatch, capsys):
    from walkie.__main__ import main
    from walkie.config import read_env_file

    home = setup_home(tmp_path, monkeypatch)
    monkeypatch.setattr("walkie.__main__._interactive", lambda: True)
    monkeypatch.setattr("walkie.__main__.getpass.getpass", lambda prompt="": "")
    assert main(["setup", "--no-plugin", "--no-bridge"]) == 0
    assert read_env_file(home / "config.env")["ELEVENLABS_API_KEY"] == ""
    assert str(home / "config.env") in capsys.readouterr().out  # where to put it


def test_a_value_is_set_in_place_and_the_rest_of_the_file_stays(tmp_path: Path):
    from walkie.config import read_env_file, set_value

    path = tmp_path / "config.env"
    path.write_text("# keys\nA=1\n# B=commented\nC=3  # note\n", encoding="utf-8")
    set_value(path, "C", "three")
    set_value(path, "B", "two words # and a hash")
    set_value(path, "D", "4")
    assert read_env_file(path) == {"A": "1", "B": "two words # and a hash", "C": "three", "D": "4"}
    assert path.read_text(encoding="utf-8").startswith("# keys\nA=1\n")


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_the_file_for_your_keys_and_its_folder_are_private(tmp_path: Path, monkeypatch):
    from walkie.__main__ import main

    home = tmp_path / "w"
    home.mkdir(mode=0o755)  # made earlier by something less careful
    monkeypatch.setenv("WALKIE_HOME", str(home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setattr("walkie.wake.ensure_models", lambda folder, model, download=None: [])
    assert main(["setup", "--no-plugin", "--no-bridge"]) == 0
    assert mode(home) == 0o700 and mode(home / "config.env") == 0o600 and mode(home / "link.token") == 0o600
