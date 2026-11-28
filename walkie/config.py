"""Settings: environment variables, or KEY=VALUE lines in ``~/.walkie/config.env``. The environment wins.

One place, one format, no secrets in code. ``walkie doctor`` shows what is set (keys masked) and what is missing; a
setting it can't read is named, not crashed on.
"""
from __future__ import annotations

import os
import re
import secrets
import shutil
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_PORT = 47614
DEFAULT_VOICE = "onwK4e9ZLuTAKqWW03F9"  # ElevenLabs premade «Daniel», a steady British voice
DEFAULT_TTS_MODEL = "eleven_v4_turbo"  # takes [deadpan]-style audio tags
DEFAULT_STT_MODEL = "scribe_v3_live"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
COMMENT = re.compile(r"\s+#.*$")  # «VALUE   # a note» — the note is not part of the value


class ConfigError(ValueError):
    """A setting that can't be read, named so it can be fixed."""


def walkie_home(environ: Mapping[str, str] | None = None) -> Path:
    environ = os.environ if environ is None else environ
    return Path(environ.get("WALKIE_HOME") or Path.home() / ".walkie").expanduser()


def read_env_file(path: Path) -> dict[str, str]:
    """KEY=VALUE lines; blank lines and ``#`` comments are skipped, a comment after an unquoted value is dropped,
    quotes around a value are removed (what's inside them is kept whole). A BOM (Notepad) is fine."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        return {}
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] in "'\"" and value[0] == value[-1]:
            value = value[1:-1]
        else:
            value = COMMENT.sub("", value) if not value.startswith("#") else ""
        values[key.strip()] = value
    return values


def _flag(name: str, value: str, default: bool) -> bool:
    if not value:
        return default
    if value.lower() in ("1", "true", "yes", "on"):
        return True
    if value.lower() in ("0", "false", "no", "off"):
        return False
    raise ConfigError(f"{name}: expected 1 or 0, got «{value}»")


def _number(name: str, value: str, kind=float):
    try:
        return kind(value)
    except ValueError:
        raise ConfigError(f"{name}: expected a number, got «{value}»") from None


@dataclass(frozen=True)
class Config:
    home: Path
    elevenlabs_key: str = ""
    gemini_key: str = ""
    gemini_model: str = DEFAULT_GEMINI_MODEL
    llm_url: str = ""  # an OpenAI-compatible endpoint in place of Gemini (OpenRouter, Groq, a local server…)
    llm_key: str = ""
    llm_model: str = ""
    voice: str = DEFAULT_VOICE
    tts_model: str = DEFAULT_TTS_MODEL
    stt_model: str = DEFAULT_STT_MODEL
    language: str = "en"  # what you speak; "" lets the speech recognition guess
    name: str = "Jarvis"  # what the assistant calls itself
    wake_model: str = "hey_jarvis_v0.1"
    wake_threshold: float = 0.5
    mic: str = ""  # a part of the input device's name; "" is the system default
    speaker: str = ""
    port: int = DEFAULT_PORT
    senior: bool = True  # a long-lived Claude Code session for questions that take thought
    senior_model: str = "opus"
    senior_dirs: tuple[Path, ...] = ()  # folders the senior may read besides your live sessions' folders
    claude: str = ""  # the Claude Code executable; "" finds it
    claude_projects: Path = field(default_factory=lambda: Path.home() / ".claude" / "projects")
    codex_home: Path = field(default_factory=lambda: Path.home() / ".codex")
    watch: tuple[str, ...] = ("claude", "codex")  # which agents' sessions walkie follows
    codex_typing: bool = False  # type into Codex's chat box (Windows); off: walkie can't check where the focus is
    spare_url: str = ""  # a second, OpenAI-compatible brain asked when the first is late or fails
    spare_key: str = ""
    spare_model: str = ""
    barge_in: bool = True  # talk over walkie to cut it short (turn off when you use speakers, not a headset)
    open_line_s: float = 12.0  # after an answer, go on without the wake word for this long
    ack: str = "Yes?"  # said when you pause after the wake word
    filler: str = "One sec."  # said when the brain takes long

    @staticmethod
    def load(environ: Mapping[str, str] | None = None) -> Config:
        environ = dict(os.environ if environ is None else environ)
        home = walkie_home(environ)
        values = {**read_env_file(home / "config.env"), **environ}

        def get(name: str, default: str = "") -> str:
            return str(values.get(name) or default).strip()

        claude_dir = Path(get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()
        return Config(
            home=home,
            elevenlabs_key=get("ELEVENLABS_API_KEY"),
            gemini_key=get("GEMINI_API_KEY") or get("GOOGLE_API_KEY"),
            gemini_model=get("WALKIE_GEMINI_MODEL", DEFAULT_GEMINI_MODEL),
            llm_url=get("WALKIE_LLM_URL"),
            llm_key=get("WALKIE_LLM_KEY"),
            llm_model=get("WALKIE_LLM_MODEL"),
            voice=get("WALKIE_VOICE", DEFAULT_VOICE),
            tts_model=get("WALKIE_TTS_MODEL", DEFAULT_TTS_MODEL),
            stt_model=get("WALKIE_STT_MODEL", DEFAULT_STT_MODEL),
            language=str(values["WALKIE_LANGUAGE"]).strip() if "WALKIE_LANGUAGE" in values else "en",
            name=get("WALKIE_NAME", "Jarvis"),
            wake_model=get("WALKIE_WAKE_MODEL", "hey_jarvis_v0.1"),
            wake_threshold=_number("WALKIE_WAKE_THRESHOLD", get("WALKIE_WAKE_THRESHOLD", "0.5")),
            mic=get("WALKIE_MIC"),
            speaker=get("WALKIE_SPEAKER"),
            port=_number("WALKIE_PORT", get("WALKIE_PORT", str(DEFAULT_PORT)), int),
            senior=_flag("WALKIE_SENIOR", get("WALKIE_SENIOR"), True),
            senior_model=get("WALKIE_SENIOR_MODEL", "opus"),
            senior_dirs=tuple(Path(p).expanduser() for p in get("WALKIE_SENIOR_DIRS").split(os.pathsep) if p.strip()),
            claude=get("WALKIE_CLAUDE"),
            claude_projects=claude_dir / "projects",
            codex_home=Path(get("CODEX_HOME") or Path.home() / ".codex").expanduser(),
            watch=tuple(w.strip().lower() for w in get("WALKIE_WATCH", "claude,codex").split(",") if w.strip()),
            codex_typing=_flag("WALKIE_CODEX_TYPING", get("WALKIE_CODEX_TYPING"), False),
            spare_url=get("WALKIE_SPARE_URL"),
            spare_key=get("WALKIE_SPARE_KEY"),
            spare_model=get("WALKIE_SPARE_MODEL"),
            barge_in=_flag("WALKIE_BARGE_IN", get("WALKIE_BARGE_IN"), True),
            open_line_s=_number("WALKIE_OPEN_LINE_S", get("WALKIE_OPEN_LINE_S", "12")),
            ack=get("WALKIE_ACK", "Yes?"),
            filler=get("WALKIE_FILLER", "One sec."),
        )

    def claude_exe(self) -> str | None:
        """Claude Code's executable: WALKIE_CLAUDE, else `claude` on PATH, else the native installer's, else the one
        inside the VS Code extension. Never an npm .cmd/.bat shim: cmd.exe re-parses what it is given."""
        if self.claude:
            return self.claude
        found = shutil.which("claude")
        if found and not found.lower().endswith((".cmd", ".bat")):
            return found
        exe = "claude.exe" if sys.platform == "win32" else "claude"
        native = Path.home() / ".local" / "bin" / exe
        if native.is_file():
            return str(native)
        bundled = sorted((Path.home() / ".vscode" / "extensions").glob(f"anthropic.claude-code-*/resources/native-binary/{exe}"),
                         key=_version)  # by number: as text «2.1.99» comes after «2.1.332»
        return str(bundled[-1]) if bundled else None

    @property
    def senior_dir(self) -> Path:
        return self.home / "senior"

    @property
    def models_dir(self) -> Path:
        return self.home / "models"

    def token(self) -> str:
        """The secret the Claude Code plugin and the VS Code bridge sign with: made once, kept in a file only you can
        read (created that way, not tightened afterwards), and never sent over the wire."""
        path = self.home / "link.token"
        try:
            kept = path.read_text(encoding="utf-8").strip()
            if len(kept) >= 32:
                return kept
        except OSError:
            pass
        token = secrets.token_hex(32)
        path.unlink(missing_ok=True)
        write_private(self.private_home() / "link.token", token)
        return token

    def private_home(self) -> Path:
        """walkie's folder, yours alone: it holds the token and the file with your keys. Made that way, and made so
        again when something less careful made it first (macOS, Linux; on Windows your profile folder is)."""
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name == "posix":
            os.chmod(self.home, 0o700)
        return self.home

    def write_port(self, port: int) -> None:
        """Where walkie listens, for the plugin and the bridge to find it (they read it next to the token)."""
        (self.private_home() / "link.port").write_text(str(port), encoding="utf-8")


def set_value(path: Path, key: str, value: str) -> None:
    """``KEY=value`` in the settings file: the key's line replaced where it is, else added at the end; every other
    line — the notes around it — stays. The file is yours alone, like the token, and is never half-written."""
    path = Path(path)
    quoted = f'"{value}"' if re.search(r"[\s#'\"]", value) else value
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        lines = []
    own = re.compile(rf"^\s*{re.escape(key)}\s*=")
    found = next((i for i, line in enumerate(lines) if own.match(line)), None)
    if found is None:
        lines.append(f"{key}={quoted}")
    else:
        lines[found] = f"{key}={quoted}"
    fresh = path.with_name(path.name + ".new")
    fresh.unlink(missing_ok=True)
    write_private(fresh, "\n".join(lines) + "\n")
    os.replace(fresh, path)


def write_private(path: Path, text: str) -> None:
    """A new file only you can read — created that way, not tightened afterwards. Fails if it is there already."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(text)


def _version(path: Path) -> tuple[int, ...]:
    """The version in «anthropic.claude-code-2.1.332-win32-x64», to sort by."""
    found = re.search(r"claude-code-(\d+(?:\.\d+)*)", str(path))
    return tuple(int(part) for part in found.group(1).split(".")) if found else ()


def mask(secret: str) -> str:
    """A key as it may be shown: whether it is set, never what it is."""
    return "set" if secret else "missing"
