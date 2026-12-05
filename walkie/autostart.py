"""walkie when you sign in (0.3.0, the radio's): `walkie autostart on` puts `walkie run` among what your system starts
at sign-in, `walkie autostart off` takes it away — and nothing else is changed.

* Windows: a shortcut in your Startup folder to pythonw — the Python with no console window — so nothing opens; walkie
  writes its walkie.log as always. PowerShell makes the shortcut (WScript.Shell), with no window either.
* macOS: a LaunchAgent (``~/Library/LaunchAgents/com.walkie.run.plist``), run at load.
* Linux: an XDG autostart entry (``~/.config/autostart/walkie.desktop``).

Only your command puts it there: walkie never adds itself.
"""
from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from xml.sax.saxutils import escape

LABEL = "com.walkie.run"
TIMEOUT_S = 60
OFF = "off — `walkie autostart on` starts walkie when you sign in"
PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{label}</string>
  <key>ProgramArguments</key><array><string>{python}</string><string>-m</string><string>walkie</string><string>run</string></array>
  <key>RunAtLoad</key><true/>
</dict>
</plist>
"""
DESKTOP = """[Desktop Entry]
Type=Application
Name=walkie
Comment=Hey Jarvis: a voice for your coding agents
Exec="{python}" -m walkie run
NoDisplay=true
X-GNOME-Autostart-enabled=true
"""


def place(platform: str = sys.platform, home: Path | None = None, environ: Mapping[str, str] = os.environ) -> Path:
    """Where walkie's entry goes on this system."""
    home = Path(home) if home is not None else Path.home()
    if platform == "win32":
        roaming = Path(environ.get("APPDATA") or home / "AppData" / "Roaming")
        return roaming / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "walkie.lnk"
    if platform == "darwin":
        return home / "Library" / "LaunchAgents" / f"{LABEL}.plist"
    return Path(environ.get("XDG_CONFIG_HOME") or home / ".config") / "autostart" / "walkie.desktop"


def windowless(python: str) -> str:
    """The Python that starts with no console window — pythonw beside python, where there is one — else python."""
    path = Path(python)
    quiet = path.with_name(path.name.replace("python", "pythonw", 1))
    return str(quiet) if path.name.lower().startswith("python") and quiet.exists() else python


def turn(on: bool, platform: str = sys.platform, python: str = sys.executable, home: Path | None = None,
         environ: Mapping[str, str] = os.environ, run: Callable = subprocess.run) -> str:
    """Puts walkie's entry in place, or takes it away: what was done, in words."""
    entry = place(platform, home, environ)
    if not on:
        existed = entry.exists()
        entry.unlink(missing_ok=True)
        return (f"walkie no longer starts when you sign in ({entry} removed)." if existed
                else "walkie wasn't set to start when you sign in.")
    entry.parent.mkdir(parents=True, exist_ok=True)
    if platform == "win32":
        def quoted(text: object) -> str:  # a PowerShell string: its quote doubled
            return "'" + str(text).replace("'", "''") + "'"

        script = (f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut({quoted(entry)}); "
                  f"$s.TargetPath = {quoted(windowless(python))}; $s.Arguments = '-m walkie run'; "
                  f"$s.WorkingDirectory = {quoted(home if home is not None else Path.home())}; $s.WindowStyle = 7; "
                  "$s.Description = 'walkie: Hey Jarvis'; $s.Save()")
        try:
            done = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                       text=True, timeout=TIMEOUT_S, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            why = (done.stderr or "").strip() if done.returncode != 0 or not entry.exists() else ""
        except (OSError, subprocess.SubprocessError) as error:
            why = f"{type(error).__name__}: {error}"
        if why or not entry.exists():
            return f"walkie could not be set to start when you sign in: {why[:200] or 'no shortcut was made'}."
    elif platform == "darwin":
        entry.write_text(PLIST.format(label=LABEL, python=escape(python)), encoding="utf-8")
    else:
        entry.write_text(DESKTOP.format(python=python), encoding="utf-8")
    return f"walkie starts when you sign in ({entry}). `walkie autostart off` takes it away."


def status() -> tuple[bool, str]:
    """For `walkie doctor`: whether walkie starts when you sign in, and where its entry is."""
    entry = place()
    return (True, str(entry)) if entry.exists() else (False, OFF)
