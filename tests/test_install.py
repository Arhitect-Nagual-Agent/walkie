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
