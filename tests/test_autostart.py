"""walkie when you sign in (0.3.0, the radio's): `walkie autostart on|off` puts `walkie run` among what your system
starts at sign-in, or takes it away — on Windows a shortcut to pythonw (no window), on macOS a LaunchAgent, on Linux
an XDG autostart entry."""
import subprocess
from pathlib import Path

from walkie import autostart


def test_each_system_has_its_place(tmp_path):
    assert autostart.place("win32", tmp_path, {"APPDATA": str(tmp_path / "Roaming")}) == (
        tmp_path / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "walkie.lnk")
    assert autostart.place("darwin", tmp_path, {}) == tmp_path / "Library" / "LaunchAgents" / "com.walkie.run.plist"
    assert autostart.place("linux", tmp_path, {}) == tmp_path / ".config" / "autostart" / "walkie.desktop"
    assert autostart.place("linux", tmp_path, {"XDG_CONFIG_HOME": str(tmp_path / "x")}) == (
        tmp_path / "x" / "autostart" / "walkie.desktop")


def test_macos_and_linux_get_an_entry_that_runs_walkie_and_lose_it(tmp_path):
    python = str(tmp_path / "my env" / "bin" / "python3 & co")
    said = autostart.turn(True, "darwin", python, tmp_path, {})
    plist = autostart.place("darwin", tmp_path, {})
    text = plist.read_text(encoding="utf-8")
    assert "<string>-m</string><string>walkie</string><string>run</string>" in text
    assert "python3 &amp; co" in text and "<key>RunAtLoad</key><true/>" in text and str(plist) in said
    assert autostart.turn(False, "darwin", python, tmp_path, {}).startswith("walkie no longer starts")
    assert not plist.exists()
    assert autostart.turn(False, "darwin", python, tmp_path, {}) == "walkie wasn't set to start when you sign in."
    autostart.turn(True, "linux", python, tmp_path, {})
    desktop = autostart.place("linux", tmp_path, {}).read_text(encoding="utf-8")
    assert f'Exec="{python}" -m walkie run' in desktop and "[Desktop Entry]" in desktop


def test_windows_gets_a_shortcut_to_pythonw_made_by_powershell(tmp_path):
    scripts = tmp_path / "it's here" / "Scripts"
    scripts.mkdir(parents=True)
    (scripts / "python.exe").write_bytes(b"")
    (scripts / "pythonw.exe").write_bytes(b"")
    environ = {"APPDATA": str(tmp_path / "Roaming")}
    ran = []

    def run(command, **options):
        ran.append(command)
        autostart.place("win32", tmp_path, environ).write_bytes(b"lnk")  # what PowerShell's Save() leaves
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    said = autostart.turn(True, "win32", str(scripts / "python.exe"), tmp_path, environ, run=run)
    script = ran[0][-1]
    assert ran[0][:4] == ["powershell", "-NoProfile", "-NonInteractive", "-Command"]
    assert "pythonw.exe" in script and "it''s here" in script and "$s.Arguments = '-m walkie run'" in script
    assert "$s.WindowStyle = 7" in script and str(autostart.place("win32", tmp_path, environ)) in said

    def fails(command, **options):
        return subprocess.CompletedProcess(command, 1, stdout="", stderr="Access denied")

    autostart.place("win32", tmp_path, environ).unlink()
    failed = autostart.turn(True, "win32", str(scripts / "python.exe"), tmp_path, environ, run=fails)
    assert failed.startswith("walkie could not be set to start") and "Access denied" in failed


def test_the_python_with_no_window_is_used_where_there_is_one(tmp_path):
    (tmp_path / "python.exe").write_bytes(b"")
    assert autostart.windowless(str(tmp_path / "python.exe")) == str(tmp_path / "python.exe")  # no pythonw beside it
    (tmp_path / "pythonw.exe").write_bytes(b"")
    assert autostart.windowless(str(tmp_path / "python.exe")) == str(tmp_path / "pythonw.exe")


def test_the_command_line_turns_it_on_and_off(monkeypatch, capsys):
    from walkie.__main__ import main

    turned = []
    monkeypatch.setattr(autostart, "turn", lambda on: turned.append(on) or f"turned {'on' if on else 'off'}")
    assert main(["autostart", "on"]) == 0 and main(["autostart", "off"]) == 0
    assert turned == [True, False] and capsys.readouterr().out.splitlines() == ["turned on", "turned off"]


def test_walkie_run_writes_why_it_did_not_start_into_its_log(tmp_path, monkeypatch, capsys):
    # started at sign-in it has no window: the log is where it says why
    import logging

    from walkie.__main__ import main

    monkeypatch.setenv("WALKIE_HOME", str(tmp_path))
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    try:
        assert main(["run"]) == 2
        assert capsys.readouterr().out.count("Missing: ELEVENLABS_API_KEY") == 1
        assert "Missing: ELEVENLABS_API_KEY" in (tmp_path / "walkie.log").read_text(encoding="utf-8")
    finally:
        walkie_log = logging.getLogger("walkie")
        for handler in list(walkie_log.handlers):  # the log's file is let go: the folder is the test's
            walkie_log.removeHandler(handler)
            handler.close()


def test_doctor_says_whether_walkie_starts_when_you_sign_in(tmp_path, monkeypatch):
    monkeypatch.setattr(autostart, "place", lambda *a, **k: Path(tmp_path / "walkie.lnk"))
    assert autostart.status() == (False, "off — `walkie autostart on` starts walkie when you sign in")
    (tmp_path / "walkie.lnk").write_bytes(b"")
    assert autostart.status() == (True, str(tmp_path / "walkie.lnk"))
