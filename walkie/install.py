"""Setting walkie up on this computer: the wake-word models, the link's token, the Claude Code plugin, the VS Code
bridge. Every step can be undone (``walkie setup --remove``), and every file walkie changes is backed up first.

* The plugin is copied to ``~/.walkie/plugin/walkie-link`` and its folder named in ``CLAUDE_CODE_PLUGIN_DIRS`` in
  the ``env`` block of ``~/.claude/settings.json``: Claude Code sessions started after that load it (those already
  open keep what they have). The copy, not your git checkout, is what sessions run: an edit in progress never reaches
  them. Or with Claude Code's own plugin manager: ``/plugin install walkie-link --marketplace <owner>/walkie``.
* The bridge is packed as a ``.vsix`` (a zip with a manifest — no npm, no vsce) and installed with VS Code's own CLI;
  a newly installed extension starts in the open window without a reload.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import stat
import subprocess
import time
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

PLUGIN = "walkie-link"
PLUGIN_FILES = (".claude-plugin/plugin.json", "hooks/hooks.json", "hooks/register.ts", "hooks/sign.mjs", "hooks/sign.d.mts")
BRIDGE_FILES = ("package.json", "extension.js")
VARIABLE = "CLAUDE_CODE_PLUGIN_DIRS"
TIMEOUT_S = 120
CONTENT_TYPES = """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension=".json" ContentType="application/json"/>
  <Default Extension=".js" ContentType="application/javascript"/>
  <Default Extension=".vsixmanifest" ContentType="text/xml"/>
</Types>
"""
MANIFEST = """<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011"
                 xmlns:d="http://schemas.microsoft.com/developer/vsx-schema-design/2011">
  <Metadata>
    <Identity Language="en-US" Id="{name}" Version="{version}" Publisher="{publisher}"/>
    <DisplayName>{display}</DisplayName>
    <Description xml:space="preserve">{description}</Description>
    <Categories>Other</Categories>
    <Properties>
      <Property Id="Microsoft.VisualStudio.Code.Engine" Value="{engine}"/>
      <Property Id="Microsoft.VisualStudio.Code.ExtensionDependencies" Value=""/>
      <Property Id="Microsoft.VisualStudio.Code.ExtensionPack" Value=""/>
      <Property Id="Microsoft.VisualStudio.Code.LocalizedLanguages" Value=""/>
    </Properties>
  </Metadata>
  <Installation>
    <InstallationTarget Id="Microsoft.VisualStudio.Code"/>
  </Installation>
  <Dependencies/>
  <Assets>
    <Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/>
  </Assets>
</PackageManifest>
"""


def source(part: str) -> Path:
    """``plugin/walkie-link`` or ``vscode/walkie-bridge``: from a git checkout, or from the installed package."""
    here = Path(__file__).resolve().parent
    for root in (here.parent, here / "_bundled"):
        if (root / part).is_dir():
            return root / part
    raise FileNotFoundError(f"{part} is not found next to walkie — run from a checkout of the repository")


# --- the Claude Code plugin ---

def install_plugin(home: Path, settings: Path) -> tuple[Path, Path | None]:
    """Copies the plugin into walkie's folder and names it in Claude Code's settings: (its folder, the backup)."""
    target = Path(home) / "plugin" / PLUGIN
    origin = source(f"plugin/{PLUGIN}")
    for name in PLUGIN_FILES:
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origin / name, target / name)
    return target, write_settings(settings, str(target), on=True)


def remove_plugin(home: Path, settings: Path) -> Path | None:
    return write_settings(settings, str(Path(home) / "plugin" / PLUGIN), on=False)


def named(settings: dict, folder: str, on: bool) -> dict:
    """The settings with ``folder`` named in (or taken out of) env[CLAUDE_CODE_PLUGIN_DIRS]; nothing else differs,
    and other folders named there stay."""
    result = copy.deepcopy(settings)
    env = result.get("env") if isinstance(result.get("env"), dict) else {}
    folders = [one for one in str(env.get(VARIABLE) or "").split(os.pathsep) if one and one != folder]
    if on:
        folders.append(folder)
    if folders:
        result["env"] = {**env, VARIABLE: os.pathsep.join(folders)}
    elif VARIABLE in env:
        result["env"] = {k: v for k, v in env.items() if k != VARIABLE}
    return result


def write_settings(path: Path, folder: str, on: bool) -> Path | None:
    """Writes the change whole or not at all, after a backup; None when nothing had to change. A settings file that
    is not a JSON object is not touched."""
    path = Path(path)
    settings = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}  # a BOM is fine
    if not isinstance(settings, dict):
        raise ValueError(f"{path} is not a JSON object — not touched")
    changed = named(settings, folder, on)
    if changed == settings:
        return None
    backup = path.with_name(f"{path.name}.bak-walkie-{time.strftime('%Y%m%d-%H%M%S')}")
    path.parent.mkdir(parents=True, exist_ok=True)
    had = path.exists()
    # the settings may hold keys in «env»: the new file and the backup are as private as the file was (new: 0600)
    private = stat.S_IMODE(path.stat().st_mode) if had else 0o600
    if had:
        shutil.copyfile(path, backup)
        os.chmod(backup, private)
    fresh = path.with_name(path.name + ".new")
    fresh.unlink(missing_ok=True)
    descriptor = os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, private)
    with os.fdopen(descriptor, "wb") as file:
        file.write((json.dumps(changed, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    os.replace(fresh, path)  # a half-written settings file would break every Claude Code session
    return backup if had else None


def plugin_status(home: Path, claude_dir: Path) -> dict:
    """Whether Claude Code loads the plugin: from walkie's copy named in its settings, or from its own plugin manager
    (`/plugin install walkie-link …`). ``how`` says which, "" when neither."""
    target = Path(home) / "plugin" / PLUGIN
    try:
        env = json.loads((Path(claude_dir) / "settings.json").read_text(encoding="utf-8-sig")).get("env") or {}
    except (OSError, ValueError, AttributeError):
        env = {}
    if all((target / n).is_file() for n in PLUGIN_FILES) and str(target) in str(env.get(VARIABLE) or "").split(os.pathsep):
        return {"installed": True, "how": f"{target}, named in CLAUDE_CODE_PLUGIN_DIRS"}
    managed = next((p for p in (Path(claude_dir) / "plugins").glob(f"**/{PLUGIN}/.claude-plugin/plugin.json")), None)
    if managed is not None:
        return {"installed": True, "how": f"installed with /plugin ({managed.parent.parent})"}
    return {"installed": False, "how": ""}


# --- the VS Code bridge ---

def pack_bridge(out_dir: Path) -> Path:
    origin = source("vscode/walkie-bridge")
    package = json.loads((origin / "package.json").read_text(encoding="utf-8"))
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{package['name']}-{package['version']}.vsix"
    manifest = MANIFEST.format(name=escape(package["name"]), version=escape(package["version"]),
                               publisher=escape(package["publisher"]), display=escape(package["displayName"]),
                               description=escape(package["description"]), engine=escape(package["engines"]["vscode"]))
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as vsix:
        vsix.writestr("[Content_Types].xml", CONTENT_TYPES)
        vsix.writestr("extension.vsixmanifest", manifest)
        for name in BRIDGE_FILES:
            vsix.write(origin / name, f"extension/{name}")
    return target


def code_cli() -> str | None:
    """VS Code's command line: ``code`` on PATH, or where the installers put it."""
    found = shutil.which("code") or shutil.which("code.cmd")
    if found:
        return found
    guesses = [Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Microsoft VS Code" / "bin" / "code.cmd",
               Path("/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code"),
               Path("/usr/share/code/bin/code")]
    return next((str(g) for g in guesses if g.exists()), None)


def run_code(*args: str) -> tuple[int, str]:
    cli = code_cli()
    if cli is None:
        return 2, ("VS Code's `code` command was not found (Command Palette → «Shell Command: Install 'code' command in "
                   "PATH»)")
    done = subprocess.run([cli, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=TIMEOUT_S)
    return done.returncode, (done.stdout + done.stderr).strip()


def install_bridge(home: Path) -> tuple[int, str]:
    vsix = pack_bridge(Path(home))
    return run_code("--install-extension", str(vsix), "--force")


def remove_bridge() -> tuple[int, str]:
    return run_code("--uninstall-extension", "walkie.walkie-bridge")


def bridge_installed() -> bool | None:
    code, out = run_code("--list-extensions")
    return None if code != 0 else "walkie.walkie-bridge" in out.lower()
