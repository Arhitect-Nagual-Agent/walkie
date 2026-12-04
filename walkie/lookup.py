"""What walkie reads when you ask (0.3.0, the radio's): VS Code's Problems and its git state through the bridge, the
senior's last note in ``~/.walkie/notes`` — each a text the brain gets as data — and a file of a session's project,
found by the name you said, so that the path walkie opens is its own, never one a model wrote."""
from __future__ import annotations

import contextlib
import getpass
import os
import shutil
import string
import sys
from collections.abc import Iterable
from pathlib import Path

from walkie.link import OFF_BRIDGE

FILES_TOLD = 8  # the worst files of Problems told to the brain
NOTE_CHARS = 12_000
FIND_DEPTH = 4  # folders below a session's folder that are looked in
FIND_LOOKED = 20_000  # files looked at in all: a huge tree is not walked to its end
SKIPPED = frozenset({"node_modules", "venv", "env", "__pycache__", "dist", "build", "target", "out", "coverage"})
NO_BRIDGE = "the VS Code bridge isn't connected"
FILES_OFF = "files.off"  # in walkie's folder: file access closed by voice


class Lookup:
    def __init__(self, link, notes: Path, home: Path) -> None:
        """``link`` — walkie's link (its ``bridge``); ``notes`` — the folder the senior writes its notes in; ``home``
        — walkie's own folder, where «close file access» leaves its flag (0.3.0, the radio's files_off)."""
        self._link, self._notes = link, Path(notes)
        self._flag = Path(home) / FILES_OFF

    def files_open(self) -> bool:
        """Whether walkie may look into your files: «close file access» by voice shuts it; only the keyboard
        (``walkie files on``) opens it again — no text a session or a model says can."""
        return not self._flag.exists()

    def close_files(self) -> None:
        self._flag.parent.mkdir(parents=True, exist_ok=True)
        self._flag.write_text("closed by voice; `walkie files on` opens it again\n", encoding="utf-8")

    def problems(self) -> str:
        done, detail, data = self._link.bridge("problems")
        if not done or not isinstance(data, dict):
            return f"VS Code's Problems could not be read: {_why(detail)}."
        errors, warnings = int(data.get("errors") or 0), int(data.get("warnings") or 0)
        if not errors and not warnings:
            return "VS Code's Problems: no errors, no warnings."
        lines = [f"VS Code's Problems: {_count(errors, 'error')}, {_count(warnings, 'warning')}."]
        for file in list(data.get("files") or [])[:FILES_TOLD]:
            path = str(file.get("file") or "")
            counts = ", ".join(_count(int(file.get(f"{k}s") or 0), k) for k in ("error", "warning") if file.get(f"{k}s"))
            lines.append(f"- {Path(path).name} ({path}): {counts}; line {file.get('line')}: {file.get('first')}")
        return "\n".join(lines)

    def git(self) -> str:
        done, detail, data = self._link.bridge("git")
        if not done or not isinstance(data, list):
            return f"git in VS Code could not be read: {_why(detail)}."
        if not data:
            return "git in VS Code: no repository in this window."
        lines = ["git in VS Code, each repository of the window:"]
        for repo in data:
            root = str(repo.get("root") or "")
            branch = f"branch {repo['branch']}" if repo.get("branch") else "no branch (a detached HEAD)"
            line = (f"- {Path(root).name} ({root}): {branch}; {repo.get('changed', 0)} changed, "
                    f"{repo.get('staged', 0)} staged, {repo.get('untracked', 0)} untracked; "
                    f"{repo.get('ahead', 0)} ahead, {repo.get('behind', 0)} behind")
            if repo.get("merging"):
                line += f"; {repo['merging']} files in a merge"
            lines.append(line)
        return "\n".join(lines)

    def disks(self, roots: list[str] | None = None, usage=shutil.disk_usage) -> str:
        """Each disk's free space (0.3.0, the radio's disk_space): sizes only — nothing in a file is read. A disk that
        cannot be read (no card in the reader) is left out."""
        said = []
        for root in disk_roots() if roots is None else roots:
            try:
                got = usage(root)
            except OSError:
                continue
            said.append(f"{root} — {got.free / 2**30:.1f} GB free of {got.total / 2**30:.1f} GB")
        return "Disks: " + "; ".join(said) + "." if said else "No disk could be read."

    def senior_note(self) -> Path | None:
        """The senior's newest note: its name is the time it was written."""
        return max(self._notes.glob("*.md"), key=lambda note: note.name, default=None)

    def senior(self) -> str:
        note = self.senior_note()
        if note is None:
            return "The senior has written no note yet."
        try:
            text = note.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return "The senior's last note could not be read."
        return f"The senior's last note ({note.stem}):\n" + (text if len(text) <= NOTE_CHARS else text[:NOTE_CHARS] + "…")

    def find(self, name: str, folders: Iterable[Path]) -> list[Path]:
        """The files named ``name`` — «app.py», «README» (no extension: any), «docs/README.md» (a part of the path) —
        in the sessions' folders, down to FIND_DEPTH, not in hidden folders, dependencies or builds."""
        wanted = name.strip().replace("\\", "/").strip("/").lower()
        if not wanted or not self.files_open():  # «../x» finds nothing as it is: the walk never leaves a folder
            return []
        bare, found, looked = "/" not in wanted, [], 0
        for folder in dict.fromkeys(Path(f) for f in folders):
            if not folder.is_dir():
                continue
            for root, dirs, files in os.walk(folder):
                depth = len(Path(root).relative_to(folder).parts)
                dirs[:] = [] if depth >= FIND_DEPTH else [d for d in dirs if not d.startswith(".") and d not in SKIPPED]
                for file in files:
                    looked += 1
                    if looked > FIND_LOOKED:
                        return found
                    path = Path(root) / file
                    if bare:
                        hit = file.lower() == wanted or Path(file).stem.lower() == wanted
                    else:  # «docs/api.md», or from the project's own folder: «api/README.md»
                        rooted = f"{folder.name}/{path.relative_to(folder).as_posix()}".lower()
                        hit = rooted == wanted or rooted.endswith("/" + wanted)
                    if hit and path not in found:
                        found.append(path)
        return found


def disk_roots(platform: str = sys.platform, mask: int | None = None) -> list[str]:
    """This system's disks: on Windows its drive letters as GetLogicalDrives knows them (``mask``) — no drive is
    touched to find them, so a card reader with no card neither stalls nor asks; elsewhere «/» and what is mounted
    under /Volumes, /media/<you> and /mnt."""
    if platform == "win32":
        if mask is None:
            import ctypes

            mask = ctypes.windll.kernel32.GetLogicalDrives()
        return [f"{letter}:\\" for i, letter in enumerate(string.ascii_uppercase) if mask >> i & 1]
    found = ["/"]
    for base in (Path("/Volumes"), Path("/media") / getpass.getuser(), Path("/mnt")):
        with contextlib.suppress(OSError):
            found += sorted(str(p) for p in base.iterdir() if p.is_dir() and not p.is_symlink())
    return found


def _count(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _why(detail: str) -> str:
    return NO_BRIDGE if detail == OFF_BRIDGE else (detail.rstrip(".") or "no answer")
