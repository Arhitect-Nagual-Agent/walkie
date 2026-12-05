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
import os
import re
import socket
import sys
import time
from functools import partial
from pathlib import Path

from walkie import __version__
from walkie.config import (
    REQUIRED_FLAGS,
    Config,
    ConfigError,
    choose_brain,
    chosen_brain,
    claude_flags,
    claude_login,
    claude_on_path,
    claude_version,
    is_shim,
    mask,
    set_value,
    walkie_home,
    write_private,
)

log = logging.getLogger("walkie")
PLUGIN_NEEDS = (2, 1, 275)  # the first Claude Code with hooks modules, which the plugin is
TESTED = (2, 1, 334)  # the newest Claude Code walkie was tested with
SIGN_IN = "run `claude auth login` and sign in with your Claude account"
NATIVE = ("is an npm .cmd/.bat shim, which runs through cmd.exe — walkie runs only a native Claude Code: `claude "
          "install` puts one into ~/.local/bin, where walkie finds it (unset WALKIE_CLAUDE, or point it there)")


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
    commands.add_parser("status", help="whether walkie runs, and what it sees in your sessions")
    commands.add_parser("stop", help="stop the walkie that runs")
    commands.add_parser("devices", help="list audio devices")
    commands.add_parser("say", help="speak a text through your voice").add_argument("text", nargs="+")
    commands.add_parser("files", help="file access: closed by voice, opened only here").add_argument(
        "state", choices=["on", "off"])
    commands.add_parser("autostart", help="start walkie when you sign in, or not").add_argument(
        "state", choices=["on", "off"])
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.command == "files":  # needs no settings: it must work whatever else is missing
        return files_access(args.state)
    if args.command == "autostart":  # nor does this (0.3.0, the radio's)
        from walkie import autostart

        print(autostart.turn(args.state == "on"))
        return 0
    try:
        config = Config.load()
    except ConfigError as error:  # named, so it can be fixed — not a traceback
        where = Path.home() / ".walkie" / "config.env"
        if args.command == "doctor" and getattr(args, "json", False):
            print(json.dumps([{"check": "Settings", "ok": False, "detail": str(error), "optional": False}]))
        else:
            print(f"✗ Settings: {error} (in {where} or the environment)")
        return 1
    return {"run": run, "setup": do_setup, "doctor": doctor, "status": status, "stop": stop, "devices": devices,
            "say": say}[args.command](config, args)


def build(config: Config):
    """Every part of walkie, wired together."""
    from walkie.audio import Mic, Speaker
    from walkie.brain import Brain, for_speech, load_prompt
    from walkie.claude_live import LiveClaude
    from walkie.diary import Diary
    from walkie.errands import Errands
    from walkie.hands import Hands
    from walkie.keyboard import make_keyboard
    from walkie.link import Link
    from walkie.lookup import Lookup
    from walkie.radio import Radio
    from walkie.reader import TELL_TIMEOUT_S, Reader, Teller, WebSearch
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
    # — on the model you chose by voice («think on Sonnet», kept in ~/.walkie/brain.json), else on WALKIE_BRAIN_MODEL
    model = LiveClaude(config.brain_dir, config.claude_exe, model=chosen_brain(config.home, config.brain_model),
                       voice=voice.stream, clean=lambda text: for_speech(text, None, tags=voice.tags))
    # what it reads besides the sessions (0.3.0): VS Code's Problems and git through the bridge, the senior's notes,
    # your files — the radio closes that by voice («close file access»), `walkie files on` opens it
    lookup = Lookup(link, config.home / "notes", config.home, Reader(config.home / "reader", config.claude_exe),
                    WebSearch(config.home / "web", config.claude_exe))
    brain = Brain(model, system, tags=voice.tags, codex_typing=keyboard is not None, lookup=lookup,
                  usual=config.brain_model, keep=partial(choose_brain, config.home, configured=config.brain_model),
                  diary=Diary(config.home / "diary", config.name) if config.diary else None)
    senior = Senior(config.senior_dir, config.home / "notes", config.claude_exe, config.senior_model,
                    effort=config.senior_effort) \
        if config.senior else None
    radio = Radio(mic=Mic(config.mic), speaker=Speaker(config.speaker), wake=WakeWord(config.models_dir, config.wake_model),
                  listener=partial(make_listener, config), voice=voice, brain=brain, watchers=watchers,
                  link=link, hands=Hands(link, watchers, keyboard, errands=Errands(config.home / "errands.json")),
                  senior=senior, name=config.name,
                  wake_threshold=config.wake_threshold, barge_in=config.barge_in, open_line_s=config.open_line_s,
                  ack=config.ack, filler=config.filler, senior_dirs=config.senior_dirs, language=config.language,
                  teller=Teller(config.home / "teller", config.claude_exe, timeout_s=TELL_TIMEOUT_S))
    link.on_state, link.on_stop = radio.state, radio.stop  # `walkie status`, `walkie stop` (0.3.0)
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


_FILE: list[logging.Handler] = []  # walkie.log's own handler, once logs() made it


def tell(text: str) -> None:
    """What `walkie run` says on starting: printed, and written to walkie.log too — started at sign-in (walkie autostart)
    it has no window, and the log is where it says why it stopped. Not to the console twice."""
    print(text)
    for handler in _FILE:
        handler.handle(log.makeRecord(log.name, logging.WARNING, __file__, 0, text, (), None))


def run(config: Config, args) -> int:
    from walkie.wake import ensure_models

    logs(config, debug=args.debug)
    if not config.elevenlabs_key:
        tell(f"Missing: ELEVENLABS_API_KEY. Put it into {config.home / 'config.env'} — see `walkie doctor`.")
        return 2
    claude = config.claude_exe()
    if not claude or not os.path.isfile(claude):
        tell("Claude Code not found: walkie thinks with it, on your Claude subscription. Install it and sign in, "
              "or set WALKIE_CLAUDE — see `walkie doctor`.")
        return 2
    if is_shim(claude):
        tell(f"Claude Code {claude} {NATIVE}.")
        return 2
    lacks = brain_lacks(claude)  # what can't be told is no reason not to start: the log says what failed
    if lacks and not claude_version(claude) > TESTED:
        tell(f"Claude Code {claude} is too old for walkie's brain (it has no {lacks[0]}): `claude update`.")
        return 2
    if lacks:  # newer than walkie was tested with: its --help may only hide the flag, as it hides --system-prompt-file
        tell(f"Note: Claude Code {claude} doesn't list {lacks[0]} in its --help. It is newer than walkie was tested "
              f"with ({'.'.join(map(str, TESTED))}) and may only hide it: starting — if walkie's brain doesn't answer, "
              f"{config.home / 'walkie.log'} says why.")
    login = claude_login(claude)
    if login is not None and not login["loggedIn"]:
        tell(f"Claude Code is not signed in: {SIGN_IN} — walkie's brain runs on your Claude subscription.")
        return 2
    ok, said = subscription(login, chosen_brain(config.home, config.brain_model))
    if ok is False:  # signed in, not with your Claude account: said, not refused — `auth status` also sees an
        tell(f"Warning: {said}.")  # apiKeyHelper of your settings, which walkie's brain doesn't load
    problems = ensure_models(config.models_dir, config.wake_model)
    if problems:
        tell("\n".join(problems))
        return 2
    try:
        radio, link = build(config)
    except OSError as error:  # the port is taken: said plainly, not as a traceback
        tell(f"walkie could not start on port {config.port}: {error}. Is walkie already running? "
              "(WALKIE_PORT sets another port.)")
        return 2
    except ValueError as error:  # a microphone or a speaker named in the settings that is not there
        tell(error)
        return 2
    link.start()
    config.write_port(link.port)
    tell(f"walkie is listening. Say «Hey {config.name}». Ctrl+C to stop. Log: {config.home / 'walkie.log'}")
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
    if asked:
        print(f"Key: saved to {env_file} (only you can read it).")
    elif not config.elevenlabs_key:
        print(f"Settings: {env_file} — put your ElevenLabs key there.")
    print("Then: `walkie doctor`, and `walkie run`.")
    return 0


def _interactive() -> bool:
    """A person at a terminal — not an agent's shell, which writes the key into the file itself."""
    return sys.stdin is not None and sys.stdin.isatty()


def ask_keys(config: Config, env_file: Path) -> int:
    """Asks for the one key walkie needs, ElevenLabs', when it is missing — without showing what is typed; Enter
    skips it. The brain needs none: it is Claude Code, on your Claude subscription. Returns how many it saved."""
    if config.elevenlabs_key:
        return 0
    typed = getpass.getpass("ElevenLabs API key — speech in and out (https://elevenlabs.io/app/settings/api-keys)\n"
                            "  paste it (hidden; Enter to skip): ").strip()
    if not typed:
        return 0
    set_value(env_file, "ELEVENLABS_API_KEY", typed)
    return 1


def doctor(config: Config, args) -> int:
    from walkie import autostart, install
    from walkie.wake import PINNED

    rows: list[dict] = []

    def check(name: str, ok: bool, detail: str, optional: bool = False) -> None:
        rows.append({"check": name, "ok": bool(ok), "detail": detail, "optional": optional})

    check("Python", sys.version_info >= (3, 10), sys.version.split()[0])
    check("ElevenLabs key", bool(config.elevenlabs_key), mask(config.elevenlabs_key) + " (speech in and out)")
    claude = config.claude_exe()
    if not claude:
        check("Claude Code", False, "not found — install it and sign in, or set WALKIE_CLAUDE; walkie's brain, the "
                                    "senior and the plugin need it")
    elif not os.path.isfile(claude):
        check("Claude Code", False, f"{claude} is not there — check WALKIE_CLAUDE")
    elif is_shim(claude):  # not run at all, not even to ask its version
        check("Claude Code", False, f"{claude} {NATIVE}")
    else:
        check("Claude Code", *claude_code(claude))
    if claude and os.path.isfile(claude) and not is_shim(claude):
        ok, said = subscription(claude_login(claude), chosen_brain(config.home, config.brain_model))
        check("Claude subscription", bool(ok), said)
    else:
        check("Claude subscription", False, "needs Claude Code")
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
    plugin = install.plugin_status(config.home, config.claude_projects.parent)
    check("Claude Code plugin", plugin["installed"], plugin["how"] or "run `walkie setup`")
    bridge = install.bridge_installed()
    check("VS Code bridge", bool(bridge), {True: "installed", False: "run `walkie setup`",
                                           None: "VS Code's `code` command not found"}[bridge], optional=True)
    check("Codex", config.codex_home.is_dir(), str(config.codex_home) if config.codex_home.is_dir() else "not used",
          optional=True)
    check("Diary", config.diary, str(config.home / "diary") if config.diary else "off — WALKIE_DIARY=1 keeps your "
                                                                                 "conversations, by day", optional=True)
    starts, where = autostart.status()
    check("Autostart", starts, where, optional=True)
    with socket.socket() as probe:
        free = probe.connect_ex(("127.0.0.1", config.port)) != 0
    check(f"Port {config.port}", free, "free" if free else "taken — is walkie already running?")
    if config.retired:
        check("Old settings", False, f"{', '.join(config.retired)} in {config.home / 'config.env'}: walkie no longer "
                                     "reads them — it thinks with Claude Code alone; you can delete them",
              optional=True)
    if getattr(args, "json", False):
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        for row in rows:
            mark = "✓" if row["ok"] else ("·" if row["optional"] else "✗")
            print(f"{mark} {row['check']}: {row['detail']}")
    return 0 if all(row["ok"] or row["optional"] for row in rows) else 1


def brain_lacks(claude: str) -> list[str] | None:
    """The flags walkie's brain can't run without that this Claude Code's --help doesn't list; None — its --help could
    not be read. One newer than walkie was tested with (TESTED) may only hide a flag from it."""
    flags = claude_flags(claude)
    return [flag for flag in REQUIRED_FLAGS if flag not in flags] if flags else None


def claude_code(claude: str) -> tuple[bool, str]:
    """doctor's «Claude Code»: whether it can carry walkie's brain, and what else to know of it."""
    version = claude_version(claude)
    said = f"{'.'.join(map(str, version)) or 'version unknown'} ({claude})"
    lacks = brain_lacks(claude)
    if lacks is None:
        return False, f"{said} — it did not answer `claude --help`"
    if lacks and not version > TESTED:
        return False, f"{said} — too old for walkie's brain (it has no {lacks[0]}): `claude update`"
    notes = []
    if lacks:
        notes.append(f"its --help doesn't list {lacks[0]}: newer than walkie was tested with "
                     f"({'.'.join(map(str, TESTED))}), it may only hide it — if walkie's brain doesn't answer, "
                     "walkie.log says why")
    if "--safe-mode" not in claude_flags(claude):
        notes.append("no --safe-mode: your own CLAUDE.md and memory go into walkie's brain (`claude update`)")
    if version and version < PLUGIN_NEEDS:
        notes.append(f"older than {'.'.join(map(str, PLUGIN_NEEDS))}: sessions started with it don't load walkie's "
                     "plugin (`claude update`; VS Code's own Claude Code updates by itself)")
    on_path = claude_on_path()  # what a terminal runs, when walkie took another
    if on_path and os.path.normcase(os.path.realpath(on_path)) != os.path.normcase(os.path.realpath(claude)):
        older = claude_version(on_path)
        if older and older < PLUGIN_NEEDS:
            notes.append(f"`claude` on your PATH is {'.'.join(map(str, older))}: sessions started with it don't load "
                         "walkie's plugin (`claude update`)")
    return True, "".join([said, *(f" — {note}" for note in notes)])


def subscription(login: dict | None, model: str) -> tuple[bool | None, str]:
    """doctor's «Claude subscription»: whether walkie's brain runs on your plan, as `claude auth status` says
    (claude_login: never who you are); None — it could not say."""
    if login is None:
        return None, "Claude Code did not say how it is signed in (`claude auth status`)"
    if not login["loggedIn"]:
        return False, f"Claude Code is not signed in — {SIGN_IN}"
    brain = f"walkie's brain is {model} on it"
    if login["authMethod"] == "claude.ai":
        plan = login["subscriptionType"]
        return True, f"{plan + ' plan' if plan else 'your Claude account'} — {brain}"
    if login["authMethod"] == "oauth_token":
        return True, f"a token of `claude setup-token` (CLAUDE_CODE_OAUTH_TOKEN) — {brain}"
    how = {"api_key": "an API key"}.get(login["authMethod"], login["authMethod"] or "something else")
    return False, (f"Claude Code is signed in with {how}, not a Claude account: walkie's brain would be billed per "
                   f"token — {SIGN_IN}")


def running(config: Config, method: str, path: str, body: dict | None = None) -> tuple[int, dict | None] | None:
    """The walkie that runs, asked by its own command line (walkie.link.ask_walkie) on the port it wrote down, under
    the token it keeps; None — none runs (or never ran here: there is no token yet, and none is made for this)."""
    from walkie.link import ask_walkie

    try:
        token = (config.home / "link.token").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    try:
        port = int((config.home / "link.port").read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        port = config.port
    return ask_walkie(port, token, method, path, body) if token else None


def stop(config: Config, args) -> int:
    """Stops the walkie that runs — as Ctrl+C in its terminal would: its brain's Claude Code goes with it."""
    print("walkie is stopping." if running(config, "POST", "/walkie/stop", {}) is not None else "walkie isn't running.")
    return 0


def status(config: Config, args) -> int:
    from walkie.brain import View, digest, names_of

    asked = running(config, "GET", "/walkie/state")
    state = asked[1] if asked is not None and asked[0] == 200 and isinstance(asked[1], dict) else None
    if state is None:
        print("walkie is not running.")
    else:
        count = int(state.get("sessions") or 0)
        told = [f"{count} live session{'' if count == 1 else 's'}",
                *([f"the brain on {state['brain']}"] if state.get("brain") else []),
                f"file access {'on' if state.get('files', True) else 'off'}"]
        quiet = int(state.get("quiet_min") or 0)
        print("walkie is running: " + ", ".join(told) + "." + (f" Quiet for {quiet} more minutes." if quiet else ""))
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


def files_access(state: str) -> int:
    """`walkie files on|off`: «close file access» by voice leaves a flag in walkie's folder; only this opens it again
    (0.3.0, the radio's files_off) — no text a session or a model says can."""
    from walkie.lookup import FILES_OFF

    flag = walkie_home() / FILES_OFF
    if state == "off":
        flag.parent.mkdir(parents=True, exist_ok=True)
        flag.write_text("closed from the keyboard; `walkie files on` opens it again\n", encoding="utf-8")
        print("File access is off.")
    else:
        flag.unlink(missing_ok=True)
        print("File access is on.")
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
    _FILE[:] = [handler]


EXAMPLE_ENV = (Path(__file__).resolve().parent / "config.env.example").read_text(encoding="utf-8") \
    if (Path(__file__).resolve().parent / "config.env.example").is_file() else "# see the README\n"


if __name__ == "__main__":
    sys.exit(main())
