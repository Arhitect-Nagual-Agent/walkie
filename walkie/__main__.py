"""walkie's command line.

    walkie setup      download the wake-word models, install the Claude Code plugin and the VS Code bridge
    walkie doctor     check keys, audio, models, Claude Code, the plugin and the bridge (--json for agents)
    walkie run        start listening
    walkie status     what walkie sees in your sessions right now (no keys, no audio)
    walkie devices    the audio devices, to pick WALKIE_MIC / WALKIE_SPEAKER
    walkie say TEXT   speak through your voice, to try it
"""
from __future__ import annotations

import argparse
import getpass
import json
import logging
import logging.handlers
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

from walkie import __version__
from walkie.config import Config, ConfigError, mask, set_value, write_private

log = logging.getLogger("walkie")
PLUGIN_NEEDS = (2, 1, 275)  # the first Claude Code with hooks modules, which the plugin is


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="walkie", description="A walkie-talkie for your coding agents.")
    parser.add_argument("--version", action="version", version=f"walkie {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run", help="start listening").add_argument("--debug", action="store_true")
    setup = commands.add_parser("setup", help="models, the Claude Code plugin and the VS Code bridge")
    setup.add_argument("--remove", action="store_true", help="take the plugin and the bridge out again")
    setup.add_argument("--no-plugin", action="store_true")
    setup.add_argument("--no-bridge", action="store_true")
    commands.add_parser("doctor", help="check that everything is in place").add_argument(
        "--json", action="store_true", help="machine-readable, for an agent setting walkie up")
    commands.add_parser("status", help="what walkie sees in your sessions")
    commands.add_parser("devices", help="list audio devices")
    commands.add_parser("say", help="speak a text through your voice").add_argument("text", nargs="+")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        config = Config.load()
    except ConfigError as error:  # named, so it can be fixed — not a traceback
        where = Path.home() / ".walkie" / "config.env"
        if args.command == "doctor" and getattr(args, "json", False):
            print(json.dumps([{"check": "Settings", "ok": False, "detail": str(error), "optional": False}]))
        else:
            print(f"✗ Settings: {error} (in {where} or the environment)")
        return 1
    return {"run": run, "setup": do_setup, "doctor": doctor, "status": status, "devices": devices,
            "say": say}[args.command](config, args)


def build(config: Config):
    """Every part of walkie, wired together."""
    from walkie.audio import Mic, Speaker
    from walkie.brain import Brain, for_speech, load_prompt
    from walkie.claude_live import LiveClaude
    from walkie.hands import Hands
    from walkie.keyboard import make_keyboard
    from walkie.link import Link
    from walkie.radio import Radio
    from walkie.senior import Senior
    from walkie.stt import make_listener
    from walkie.tts import make_voice
    from walkie.wake import WakeWord

    link = Link(config.port, config.token())
    watchers = make_watchers(config, linked=lambda: set(link.sessions()), asks=link.asks)
    keyboard = make_keyboard() if config.codex_typing and "codex" in config.watch else None
    voice = make_voice(config)
    system = load_prompt(config.home, config.name, voice.tags, codex_typing=keyboard is not None)
    # the brain: a live Claude Code session on your Claude subscription, in a folder of its own; its words go into
    # the voice's socket as it writes them
    model = LiveClaude(config.home / "brain", config.claude_exe, voice=voice.stream,
                       clean=lambda text: for_speech(text, None, tags=voice.tags))
    brain = Brain(model, system, tags=voice.tags, codex_typing=keyboard is not None)
    senior = Senior(config.senior_dir, config.home / "notes", config.claude_exe, config.senior_model) \
        if config.senior else None
    radio = Radio(mic=Mic(config.mic), speaker=Speaker(config.speaker), wake=WakeWord(config.models_dir, config.wake_model),
                  listener=lambda terms: make_listener(config, terms), voice=voice, brain=brain, watchers=watchers,
                  link=link, hands=Hands(link, watchers, keyboard), senior=senior, name=config.name,
                  wake_threshold=config.wake_threshold, barge_in=config.barge_in, open_line_s=config.open_line_s,
                  ack=config.ack, filler=config.filler, senior_dirs=config.senior_dirs)
    return radio, link


def make_watchers(config: Config, linked=set, asks=dict):
    from walkie.sessions import ClaudeWatcher, CodexWatcher, Watchers

    senior_folder = re.sub(r"[^A-Za-z0-9]", "-", str(config.senior_dir))  # how Claude Code names a project folder
    parts = []
    if "claude" in config.watch:
        parts.append(ClaudeWatcher(config.claude_projects, linked=linked, skip=(senior_folder,), asks=asks))
    if "codex" in config.watch:
        parts.append(CodexWatcher(config.codex_home))
    return Watchers(*parts)


def run(config: Config, args) -> int:
    from walkie.wake import ensure_models

    logs(config, debug=args.debug)
    if not config.elevenlabs_key:
        print(f"Missing: ELEVENLABS_API_KEY. Put it into {config.home / 'config.env'} — see `walkie doctor`.")
        return 2
    if not config.claude_exe():
        print("Claude Code not found: walkie thinks with it, on your Claude subscription. Install it and sign in, "
              "or set WALKIE_CLAUDE — see `walkie doctor`.")
        return 2
    problems = ensure_models(config.models_dir, config.wake_model)
    if problems:
        print("\n".join(problems))
        return 2
    try:
        radio, link = build(config)
    except OSError as error:  # the port is taken: said plainly, not as a traceback
        print(f"walkie could not start on port {config.port}: {error}. Is walkie already running? "
              "(WALKIE_PORT sets another port.)")
        return 2
    except ValueError as error:  # a microphone or a speaker named in the settings that is not there
        print(error)
        return 2
    link.start()
    config.write_port(link.port)
    print(f"walkie is listening. Say «Hey {config.name}». Ctrl+C to stop. Log: {config.home / 'walkie.log'}")
    try:
        radio.run()
    except KeyboardInterrupt:
        pass
    finally:
        radio.stop()
        link.stop()
    return 0


def do_setup(config: Config, args) -> int:
    from walkie import install
    from walkie.wake import ensure_models

    settings = config.claude_projects.parent / "settings.json"
    if args.remove:
        backup = install.remove_plugin(config.home, settings)
        print("Plugin: taken out of Claude Code's settings" + (f" (backup: {backup})." if backup else " (it was not there)."))
        code, out = install.remove_bridge()
        print(f"Bridge: {out or 'removed'}")
        return 0
    config.token()
    problems = ensure_models(config.models_dir, config.wake_model)
    print("Wake-word models: " + ("ok" if not problems else "; ".join(problems)))
    if not args.no_plugin:
        folder, backup = install.install_plugin(config.home, settings)
        print(f"Claude Code plugin: {folder}" + (f" (settings backup: {backup})" if backup else ""))
        print("  Sessions you open from now on load it; restart the ones already open.")
    if not args.no_bridge:
        code, out = install.install_bridge(config.home)
        print("VS Code bridge: " + ("installed" if code == 0 else f"not installed — {out}"))
    env_file = config.private_home() / "config.env"
    if not env_file.exists():
        write_private(env_file, EXAMPLE_ENV)  # it will hold your keys: yours alone from its first byte
    asked = ask_keys(config, env_file) if _interactive() else 0
    missing = [name for name, value in (("ELEVENLABS_API_KEY", config.elevenlabs_key),
                                        ("GEMINI_API_KEY", config.gemini_key or config.llm_url)) if not value]
    if asked:
        print(f"Keys: saved to {env_file} (only you can read it).")
    if len(missing) > asked:
        print(f"Settings: {env_file} — put your keys there.")
    print("Then: `walkie doctor`, and `walkie run`.")
    return 0


def _interactive() -> bool:
    """A person at a terminal — not an agent's shell, which writes the keys into the file itself."""
    return sys.stdin is not None and sys.stdin.isatty()


def ask_keys(config: Config, env_file: Path) -> int:
    """Asks for the keys that are missing, without showing what is typed; Enter skips one. Returns how many it
    saved."""
    saved = 0
    wanted = (("ELEVENLABS_API_KEY", config.elevenlabs_key,
               "ElevenLabs API key — speech in and out (https://elevenlabs.io/app/settings/api-keys)"),
              ("GEMINI_API_KEY", config.gemini_key or config.llm_url,
               "Gemini API key — the fast brain, the free tier works (https://aistudio.google.com/apikey)"))
    for name, have, what in wanted:
        if have:
            continue
        typed = getpass.getpass(f"{what}\n  paste it (hidden; Enter to skip): ").strip()
        if typed:
            set_value(env_file, name, typed)
            saved += 1
    return saved


def doctor(config: Config, args) -> int:
    from walkie import install
    from walkie.wake import PINNED

    rows: list[dict] = []

    def check(name: str, ok: bool, detail: str, optional: bool = False) -> None:
        rows.append({"check": name, "ok": bool(ok), "detail": detail, "optional": optional})

    check("Python", sys.version_info >= (3, 10), sys.version.split()[0])
    check("ElevenLabs key", bool(config.elevenlabs_key), mask(config.elevenlabs_key) + " (speech in and out)")
    claude = config.claude_exe()
    check("Brain", bool(claude), "a live Claude Code session (opus) on your Claude subscription"
          + ("" if claude else " — Claude Code not found"))
    try:
        import sounddevice as sd

        check("Microphone", True, config.mic or str(sd.query_devices(kind="input")["name"]))
        check("Speaker", True, config.speaker or str(sd.query_devices(kind="output")["name"]))
    except Exception as error:  # noqa: BLE001
        check("Audio", False, f"{type(error).__name__}: {error}")
    models = [config.models_dir / n for n in ("melspectrogram.onnx", "embedding_model.onnx", f"{config.wake_model}.onnx")]
    present = all(m.is_file() for m in models)
    check("Wake-word models", present, str(config.models_dir) + ("" if present else " — run `walkie setup`")
          + ("" if f"{config.wake_model}.onnx" in PINNED else " (your own model)"))
    version = ""
    if claude:
        try:
            version = subprocess.run([claude, "--version"], capture_output=True, text=True, timeout=20).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            version = ""
    found = re.match(r"(\d+)\.(\d+)\.(\d+)", version)
    if found and tuple(map(int, found.groups())) < PLUGIN_NEEDS:
        version += (f" — older than {'.'.join(map(str, PLUGIN_NEEDS))}: sessions started with it don't load walkie's "
                    "plugin (`claude update`; VS Code's own Claude Code updates by itself)")
    check("Claude Code", bool(version), version or "not found — set WALKIE_CLAUDE; walkie's brain, the senior and the "
                                                    "plugin need it")
    plugin = install.plugin_status(config.home, config.claude_projects.parent)
    check("Claude Code plugin", plugin["installed"], plugin["how"] or "run `walkie setup`")
    bridge = install.bridge_installed()
    check("VS Code bridge", bool(bridge), {True: "installed", False: "run `walkie setup`",
                                           None: "VS Code's `code` command not found"}[bridge], optional=True)
    check("Codex", config.codex_home.is_dir(), str(config.codex_home) if config.codex_home.is_dir() else "not used",
          optional=True)
    with socket.socket() as probe:
        free = probe.connect_ex(("127.0.0.1", config.port)) != 0
    check(f"Port {config.port}", free, "free" if free else "taken — is walkie already running?")
    if getattr(args, "json", False):
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        for row in rows:
            mark = "✓" if row["ok"] else ("·" if row["optional"] else "✗")
            print(f"{mark} {row['check']}: {row['detail']}")
    return 0 if all(row["ok"] or row["optional"] for row in rows) else 1


def status(config: Config, args) -> int:
    from walkie.brain import View, digest, names_of

    watchers = make_watchers(config)
    now = time.time()
    sessions, _ = watchers.poll(now)
    view = View(sessions, now, watchers.closed(now), watchers.threads())
    print(digest(view, names_of(view)))
    return 0


def devices(config: Config, args) -> int:
    import sounddevice as sd

    print(sd.query_devices())
    return 0


def say(config: Config, args) -> int:
    from walkie.audio import Speaker
    from walkie.brain import for_speech
    from walkie.tts import make_voice

    if not config.elevenlabs_key:
        print("ELEVENLABS_API_KEY is missing.")
        return 2
    voice = make_voice(config)
    Speaker(config.speaker).play(voice.speech(for_speech(" ".join(args.text), tags=voice.tags)))
    return 0


def logs(config: Config, debug: bool) -> None:
    config.private_home()
    handler = logging.handlers.RotatingFileHandler(config.home / "walkie.log", maxBytes=1_000_000, backupCount=3,
                                                   encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(threadName)s %(message)s"))
    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
    log.addHandler(handler)
    log.addHandler(console)
    log.setLevel(logging.DEBUG if debug else logging.INFO)


EXAMPLE_ENV = (Path(__file__).resolve().parent / "config.env.example").read_text(encoding="utf-8") \
    if (Path(__file__).resolve().parent / "config.env.example").is_file() else "# see the README\n"


if __name__ == "__main__":
    sys.exit(main())
