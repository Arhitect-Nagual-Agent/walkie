"""What walkie reads when you ask (0.3.0, the radio's): VS Code's Problems and its git state through the bridge, the
senior's last note in ``~/.walkie/notes`` — each a text the brain gets as data — and a file of a session's project,
found by the name you said, so that the path walkie opens is its own, never one a model wrote."""
from __future__ import annotations

import contextlib
import getpass
import os
import re
import shutil
import string
import sys
from collections.abc import Iterable
from datetime import datetime
from fnmatch import fnmatch
from pathlib import Path

from walkie import lang
from walkie.link import OFF_BRIDGE
from walkie.senior import NEVER_FOLDERS, NEVER_NAMES

FILES_TOLD = 8  # the worst files of Problems told to the brain
NOTE_CHARS = 12_000
FIND_DEPTH = 4  # folders below a session's folder that are looked in
FIND_LOOKED = 20_000  # files looked at in all: a huge tree is not walked to its end
SKIPPED = frozenset({"node_modules", "venv", "env", "__pycache__", "dist", "build", "target", "out", "coverage"})
NO_BRIDGE = "the VS Code bridge isn't connected"
FILES_OFF = "files.off"  # in walkie's folder: file access closed by voice
FILES_CLOSED = "File access is off — only the keyboard turns it on: walkie files on."
HOME_FOLDERS = ("Downloads", "Desktop", "Documents")  # yours, besides the sessions' folders
SAID_FOLDERS = {"downloads": "Downloads", "загрузки": "Downloads", "desktop": "Desktop", "рабочий стол": "Desktop",
                "documents": "Documents", "документы": "Documents"}
FILES_TOLD, LISTED = 15, 30


class Lookup:
    def __init__(self, link, notes: Path, home: Path, reader=None, searcher=None) -> None:
        """``link`` — walkie's link (its ``bridge``); ``notes`` — the folder the senior writes its notes in; ``home``
        — walkie's own folder, where «close file access» leaves its flag (0.3.0, the radio's files_off); ``reader`` —
        what reads what is inside a file, ``searcher`` — what searches the web (walkie.reader)."""
        self._link, self._notes, self._reader, self._searcher = link, Path(notes), reader, searcher
        self._flag = Path(home) / FILES_OFF

    def web(self, query: str) -> str:
        """The web's short answer to ``query`` (0.3.0, the radio's web_search), from walkie.reader's own search."""
        if self._searcher is None:
            return "The web can't be searched here."
        answer = self._searcher.ask(query)
        return f"From the web: {answer}" if answer else "The web search gave no answer just now."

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
        bare, found = "/" not in wanted, []
        for folder, path in self._files(folders):
            if bare:
                hit = path.name.lower() == wanted or path.stem.lower() == wanted
            else:  # «docs/api.md», or from the project's own folder: «api/README.md»
                rooted = f"{folder.name}/{path.relative_to(folder).as_posix()}".lower()
                hit = rooted == wanted or rooted.endswith("/" + wanted)
            if hit and path not in found:
                found.append(path)
        return found

    def find_files(self, words: str, folders: Iterable[Path]) -> str:
        """The files whose names hold all of ``words`` (0.3.0, the radio's find_files) in the sessions' folders and
        your Downloads, Desktop and Documents — the newest first: name, size, when changed, where. Never what is in
        them."""
        if not self.files_open():
            return FILES_CLOSED
        wanted = re.findall(r"\w+", words.lower())
        if not wanted:
            return "Which file? Say words of its name."
        found = []
        for _, path in self._files(self.places(folders)):
            if all(_holds(path.name, word) for word in wanted):
                with contextlib.suppress(OSError):
                    found.append((path.stat().st_mtime, path))
        if not found:
            return f"No file with «{words}» in its name in your sessions' folders, Downloads, Desktop or Documents."
        found.sort(reverse=True)
        lines = [f"Files with «{words}» in their names, the newest first:"]
        for when, path in found[:FILES_TOLD]:
            lines.append(f"- {path.name} — {_size(path.stat().st_size)}, changed "
                         f"{datetime.fromtimestamp(when):%d.%m.%Y %H:%M} — in {path.parent}")
        if len(found) > FILES_TOLD:
            lines.append(f"…and {len(found) - FILES_TOLD} more.")
        return "\n".join(lines)

    def list_folder(self, name: str, folders: Iterable[Path]) -> str:
        """What is in a folder walkie may look in (0.3.0, the radio's list_folder): a session's folder by its name, or
        Downloads, Desktop, Documents — and a folder inside one of them («downloads/old»). Names and sizes only."""
        if not self.files_open():
            return FILES_CLOSED
        place = self._place(name, folders)
        if place is None:
            return "I can look only in your sessions' folders, Downloads, Desktop and Documents."
        entries = [p for p in place.iterdir() if not p.name.startswith(".")]
        dirs = sorted((p for p in entries if p.is_dir()), key=lambda p: p.name.lower())
        files = sorted((p for p in entries if p.is_file()), key=lambda p: p.name.lower())
        lines = [f"In {place}: {_count(len(dirs), 'folder')}, {_count(len(files), 'file')}."]
        lines += [f"- {d.name}/" for d in dirs[:LISTED]]
        lines += [f"- {f.name} — {_size(f.stat().st_size)}" for f in files[:LISTED]]
        return "\n".join(lines)

    def read_file(self, name: str, question: str, folders: Iterable[Path]) -> str:
        """The answer to ``question`` from the one file named ``name`` where walkie may look (0.3.0, the radio's
        read_file) — read by walkie.reader, a Claude Code of its own; the brain gets this answer and nothing else."""
        if not self.files_open():
            return FILES_CLOSED
        if self._reader is None:
            return "Files can't be read here."
        found = self.find(name, self.places(folders))
        if not found:
            return f"No file named {name} in your sessions' folders, Downloads, Desktop or Documents."
        if len(found) > 1:
            return (f"There are {len(found)} files named {name}: in "
                    f"{', '.join(dict.fromkeys(str(f.parent) for f in found[:4]))}. Which one?")
        path = found[0]
        if any(fnmatch(path.name.lower(), name.lower()) for name in NEVER_NAMES) or \
                any(part.lower() in NEVER_FOLDERS for part in path.parts):
            return f"{path.name} may hold keys: I never read such files."
        try:
            with path.open("rb") as file:
                head = file.read(4096)
        except OSError:
            return f"{path.name} could not be opened."
        if b"\0" in head:
            return f"{path.name} is not a text file: I read only text."
        answer = self._reader.ask(path, question or "What is in it?")
        return f"From {path.name}: {answer}" if answer else f"{path.name} could not be read just now."

    def places(self, folders: Iterable[Path]) -> list[Path]:
        """Where walkie may look into your files: the live sessions' folders, your Downloads, Desktop and Documents."""
        home = Path.home()
        return list(dict.fromkeys([*(Path(f) for f in folders), *(home / name for name in HOME_FOLDERS)]))

    def _place(self, name: str, folders: Iterable[Path]) -> Path | None:
        parts = [part.strip() for part in name.replace("\\", "/").split("/") if part.strip()]
        if not parts or any(part == ".." or part.startswith(".") for part in parts):
            return None
        first = SAID_FOLDERS.get(parts[0].lower(), parts[0]).lower()
        base = next((place for place in self.places(folders) if place.name.lower() == first), None)
        place = base.joinpath(*parts[1:]) if base is not None else None
        return place if place is not None and place.is_dir() else None

    def _files(self, folders: Iterable[Path]):
        """Every file walkie may look at under ``folders`` — (the folder, the file): down to FIND_DEPTH, not in hidden
        folders, dependencies or builds, FIND_LOOKED at most."""
        looked = 0
        for folder in dict.fromkeys(Path(f) for f in folders):
            if not folder.is_dir():
                continue
            for root, dirs, files in os.walk(folder):
                depth = len(Path(root).relative_to(folder).parts)
                dirs[:] = [] if depth >= FIND_DEPTH else [d for d in dirs if not d.startswith(".") and d not in SKIPPED]
                for file in files:
                    looked += 1
                    if looked > FIND_LOOKED:
                        return
                    yield folder, Path(root) / file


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


def _holds(name: str, word: str) -> bool:
    """Whether a file's name holds a word you said: as it is, by its stem («invoices» — «invoi» in «invoice.pdf»), and
    a Russian word for a Latin name by how it sounds («мастер» in «master-plan.md»; walkie.lang.sounds)."""
    name, stem = name.lower(), word[:5]
    if stem in name:
        return True
    return lang.cyrillic(word) and not lang.cyrillic(name) and lang.sounds(word)[:5] in lang.sounds(name)


def _size(n: int) -> str:
    for unit, size in (("GB", 2**30), ("MB", 2**20), ("KB", 2**10)):
        if n >= size:
            return f"{n / size:.1f} {unit}"
    return f"{n} bytes"


def _count(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _why(detail: str) -> str:
    return NO_BRIDGE if detail == OFF_BRIDGE else (detail.rstrip(".") or "no answer")
