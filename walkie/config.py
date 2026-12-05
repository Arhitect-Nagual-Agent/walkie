"""Settings: environment variables, or KEY=VALUE lines in ``~/.walkie/config.env``. The environment wins.

One place, one format, no secrets in code. ``walkie doctor`` shows what is set (keys masked) and what is missing; a
setting it can't read is named, not crashed on.
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("walkie")

DEFAULT_PORT = 47614
DEFAULT_VOICE = "onwK4e9ZLuTAKqWW03F9"  # ElevenLabs premade «Daniel», a steady British voice
DEFAULT_TTS_MODEL = "eleven_v4_turbo"  # takes [deadpan]-style audio tags
DEFAULT_STT_MODEL = "scribe_v3_live"
COMMENT = re.compile(r"\s+#.*$")  # «VALUE   # a note» — the note is not part of the value
# the brains of walkie 0.1 (Gemini, an OpenAI-compatible endpoint, a spare one): no longer read, and named where they
# are still in your file
RETIRED = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "WALKIE_GEMINI_MODEL", "WALKIE_LLM_URL", "WALKIE_LLM_KEY",
           "WALKIE_LLM_MODEL", "WALKIE_SPARE_URL", "WALKIE_SPARE_KEY", "WALKIE_SPARE_MODEL")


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
    brain_model: str = "opus"  # the model of walkie's brain, a live Claude Code session on your Claude subscription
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
    senior_effort: str = "medium"  # how hard the senior thinks (Claude Code's --effort): quicker answers
    senior_dirs: tuple[Path, ...] = ()  # folders the senior may read besides your live sessions' folders
    claude: str = ""  # the Claude Code executable; "" finds it
    claude_projects: Path = field(default_factory=lambda: Path.home() / ".claude" / "projects")
    codex_home: Path = field(default_factory=lambda: Path.home() / ".codex")
    watch: tuple[str, ...] = ("claude", "codex")  # which agents' sessions walkie follows
    codex_typing: bool = False  # type into Codex's chat box (Windows); off: walkie can't check where the focus is
    barge_in: bool = True  # talk over walkie to cut it short (turn off when you use speakers, not a headset)
    open_line_s: float = 12.0  # after an answer, go on without the wake word for this long
    ack: str = "Yes?"  # said when you pause after the wake word
    filler: str = "One sec."  # said when the brain takes long
    diary: bool = False  # every exchange kept in ~/.walkie/diary, by day (0.3.0): what you say stays on your disk
    retired: tuple[str, ...] = ()  # the settings of walkie 0.1's brains still set in your file (RETIRED)

    @staticmethod
    def load(environ: Mapping[str, str] | None = None) -> Config:
        environ = dict(os.environ if environ is None else environ)
        home = walkie_home(environ)
        written = read_env_file(home / "config.env")
        values = {**written, **environ}

        def get(name: str, default: str = "") -> str:
            return str(values.get(name) or default).strip()

        claude_dir = Path(get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()
        return Config(
            home=home,
            elevenlabs_key=get("ELEVENLABS_API_KEY"),
            brain_model=get("WALKIE_BRAIN_MODEL", "opus"),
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
            senior_effort=get("WALKIE_SENIOR_EFFORT", "medium"),
            senior_dirs=tuple(Path(p).expanduser() for p in get("WALKIE_SENIOR_DIRS").split(os.pathsep) if p.strip()),
            claude=get("WALKIE_CLAUDE"),
            claude_projects=claude_dir / "projects",
            codex_home=Path(get("CODEX_HOME") or Path.home() / ".codex").expanduser(),
            watch=tuple(w.strip().lower() for w in get("WALKIE_WATCH", "claude,codex").split(",") if w.strip()),
            codex_typing=_flag("WALKIE_CODEX_TYPING", get("WALKIE_CODEX_TYPING"), False),
            barge_in=_flag("WALKIE_BARGE_IN", get("WALKIE_BARGE_IN"), True),
            diary=_flag("WALKIE_DIARY", get("WALKIE_DIARY"), False),
            open_line_s=_number("WALKIE_OPEN_LINE_S", get("WALKIE_OPEN_LINE_S", "12")),
            ack=get("WALKIE_ACK", "Yes?"),
            filler=get("WALKIE_FILLER", "One sec."),
            retired=tuple(name for name in RETIRED if written.get(name, "").strip()),
        )

    def claude_exe(self) -> str | None:
        """Claude Code's executable: WALKIE_CLAUDE if set, as it is (an npm .cmd/.bat shim there is refused by `walkie
        run` and shown by doctor); else the newest of `claude` on PATH, the native installer's and the one inside the
        VS Code extension — an install that stopped updating lacks what walkie's brain needs (--safe-mode keeps your
        own CLAUDE.md and memory out of it); of the same version, the one on PATH. Never a shim of its own finding."""
        if self.claude:
            return self.claude
        exe = "claude.exe" if sys.platform == "win32" else "claude"
        found = []
        on_path = claude_on_path()
        if on_path:
            found.append(on_path)
        native = Path.home() / ".local" / "bin" / exe
        if native.is_file():
            found.append(str(native))
        bundled = sorted((Path.home() / ".vscode" / "extensions").glob(f"anthropic.claude-code-*/resources/native-binary/{exe}"),
                         key=_version)  # by number: as text «2.1.99» comes after «2.1.332»
        if bundled:
            found.append(str(bundled[-1]))
        unique, seen = [], set()
        for path in found:  # `claude` on PATH is often the native installer's own
            same = os.path.normcase(os.path.realpath(path))
            if same not in seen:
                seen.add(same)
                unique.append(path)
        if len(unique) <= 1:
            return unique[0] if unique else None
        return max(unique, key=claude_version)  # of equal ones max keeps the first: the one on PATH

    @property
    def brain_dir(self) -> Path:
        return self.home / "brain"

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


# What of Claude Code's own variables walkie's Claude Code runs (the brain, the senior) are given: how to sign in with
# your subscription, where Git Bash is, and that you want it to send nothing it doesn't need. Nothing of a session
# walkie may have been started from.
OWN_RUN_KEPT = ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_GIT_BASH_PATH",
                "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC")
# What they never get: the rest of Claude Code's variables; any ANTHROPIC_ one — a key or a token bills per token, a
# gateway's address or headers would get your subscription's sign-in, a model name would put another model under
# «opus»; how long it thinks before its first word, whether it caches
OWN_RUN_DROPPED = re.compile(r"CLAUDE|ANTHROPIC_|MAX_THINKING_TOKENS$|DISABLE_PROMPT_CACHING", re.I)
ASK_S = 20.0  # `--version`, `--help`, `auth status` answer within a second (02.12); one that hangs is not waited for
# the brain's flags: what it can't run without (both Claude Codes of 02.12, 2.1.138 and 2.1.334, list them all in
# --help; --system-prompt-file both have, unlisted), and what an older Claude Code lacks
REQUIRED_FLAGS = ("--input-format", "--output-format", "--include-partial-messages", "--tools", "--strict-mcp-config",
                  "--setting-sources", "--no-session-persistence")
OPTIONAL_FLAGS = ("--safe-mode", "--disable-slash-commands", "--effort", "--json-schema")  # the last: the senior's
VERSION = re.compile(r"\d+(?:\.\d+)+")
SHOWN = re.compile(r"[A-Za-z0-9_.-]{1,24}")  # a value of `claude auth status` that may be shown: a word, nothing else
_ASKED: dict[tuple, str] = {}


def own_run_env(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """The environment of walkie's own Claude Code runs: yours — your PATH, your proxy and its certificates, the
    telemetry you turned off — without what would change walkie's brain. Started from a Claude Code session's
    terminal, walkie inherits that session's variables — its plugins (CLAUDE_CODE_PLUGIN_DIRS: walkie's own plugin
    would load into walkie's own brain), its effort, its id, what its settings put into its environment; an API key in
    your environment would bill the brain per token, an ANTHROPIC_BASE_URL would send your subscription's sign-in to
    another server. None of them go on (OWN_RUN_DROPPED) but OWN_RUN_KEPT: the brain runs on your Claude
    subscription. WALKIE_LINK=0 keeps the run off walkie's link."""
    environ = os.environ if environ is None else environ
    kept = {name: value for name, value in environ.items()
            if name.upper() in OWN_RUN_KEPT or not OWN_RUN_DROPPED.match(name)}
    return {**kept, "WALKIE_LINK": "0"}


def claude_version(exe: str) -> tuple[int, ...]:
    """Its version: from the VS Code extension's folder name, else as ``--version`` says it; () — unknown."""
    named = _version(Path(exe))
    if named:
        return named
    found = VERSION.search(_asked(exe, "--version"))
    return tuple(int(part) for part in found.group(0).split(".")) if found else ()


def claude_flags(exe: str) -> frozenset[str]:
    """Which of walkie's flags (REQUIRED_FLAGS, OPTIONAL_FLAGS) this Claude Code has: those its --help lists as
    options of their own — a flag named inside another option's text is not one it has. A flag it does not know would
    end it at once. None at all: its --help could not be read."""
    text = _asked(exe, "--help")
    return frozenset(flag for flag in REQUIRED_FLAGS + OPTIONAL_FLAGS
                     if re.search(rf"^ {{0,4}}(?:-\w, )?{re.escape(flag)}(?=[\s,=<\[]|$)", text, re.M))


def claude_on_path() -> str | None:
    """The `claude` a terminal runs — never an npm .cmd/.bat shim."""
    found = shutil.which("claude")
    return found if found and not is_shim(found) else None


def is_shim(exe: str) -> bool:
    """An npm .cmd/.bat shim: Windows runs it through cmd.exe, which re-parses the command line it is given, and a
    kill of it leaves the Claude Code it started running."""
    return str(exe).lower().endswith((".cmd", ".bat"))


BRAIN_CHOICE = "brain.json"  # in walkie's folder: the model chosen by voice («think on Sonnet», 0.3.0)
BRAIN_MODELS = ("opus", "sonnet", "haiku", "fable")  # what walkie's brain is moved to by voice


def chosen_brain(home: Path, configured: str) -> str:
    """The model walkie's brain thinks on: the one you chose by voice, while WALKIE_BRAIN_MODEL is what it was when
    you chose it — a setting changed since is the newer word, and wins; else the setting."""
    try:
        kept = json.loads((Path(home) / BRAIN_CHOICE).read_text(encoding="utf-8-sig"))  # PowerShell 5.1 writes a BOM
    except (OSError, ValueError):
        return configured
    if isinstance(kept, dict) and kept.get("model") in BRAIN_MODELS and kept.get("over") == configured:
        return kept["model"]
    return configured


def choose_brain(home: Path, model: str, configured: str) -> None:
    """Keeps the model you chose by voice for walkie's next start, over the setting it had then (``configured``)."""
    path = Path(home) / BRAIN_CHOICE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"model": model, "over": configured}), encoding="utf-8")


def claude_login(exe: str) -> dict | None:
    """How this Claude Code is signed in, as ``claude auth status --json`` says to walkie's own runs (own_run_env, no
    API key): ``loggedIn``; ``authMethod`` — «claude.ai» is your Claude account, «oauth_token» a token of
    `claude setup-token`; ``subscriptionType`` — your plan. None when it can't say. It tells your e-mail and your
    organization too: they are not kept, so nothing can show or log them."""
    done = _run(exe, "auth", "status", "--json")
    try:
        said = json.loads(done.stdout) if done is not None else None  # signed out, it says so and exits 1
    except ValueError:
        said = None
    if not isinstance(said, dict) or not isinstance(said.get("loggedIn"), bool):
        log.warning("Claude Code %s auth status: no answer", exe)
        return None

    def word(name: str) -> str:
        value = said.get(name)
        return value if isinstance(value, str) and SHOWN.fullmatch(value) else ""
    return {"loggedIn": said["loggedIn"], "authMethod": word("authMethod"), "subscriptionType": word("subscriptionType")}


def _run(exe: str, *arguments: str) -> subprocess.CompletedProcess | None:
    """This Claude Code run with ``arguments``, nothing of yours (own_run_env) and no window; None — it could not be."""
    try:
        return subprocess.run([str(exe), *arguments], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=ASK_S, env=own_run_env(),
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as error:
        log.warning("Claude Code %s %s: %s", exe, " ".join(arguments), error)
        return None


def _asked(exe: str, argument: str) -> str:
    """What this Claude Code prints for ``--version`` or ``--help``: asked once per file (its size and date tell an
    update), with nothing of yours (own_run_env); "" when it can't be asked — and then it is asked again next time."""
    try:
        stat = os.stat(exe)
    except OSError:
        return ""
    key = (os.path.normcase(str(exe)), argument, stat.st_size, stat.st_mtime_ns)
    if key not in _ASKED:
        done = _run(exe, argument)
        if done is None:
            return ""
        if done.returncode != 0 or not (done.stdout or "").strip():
            log.warning("Claude Code %s %s: exit %s", exe, argument, done.returncode)
            return ""
        _ASKED[key] = done.stdout
    return _ASKED[key]


def mask(secret: str) -> str:
    """A key as it may be shown: whether it is set, never what it is."""
    return "set" if secret else "missing"
