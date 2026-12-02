"""How soon walkie answers you, end to end, without a microphone or a speaker: a phrase in ElevenLabs' voice goes into
Scribe at the pace of speech, Scribe's text to the brain (a live Claude Code session on your Claude subscription,
started as the wake word starts it), the brain's words into the voice's socket, and the sound into a file.

    python tools/measure_voice.py            # the phrases below, once
    python tools/measure_voice.py 3          # three times each

For each phrase it prints what was heard and said, and the times: you stop talking → Scribe's text; the text → the
brain's first words (or its decision); its first words → the first sound; you stop talking → the first sound. The
sessions are invented and the actions only looked at; the sound is kept in ~/.walkie/measure/. It spends a little of
your ElevenLabs quota: each phrase is spoken once, and each answer is said.
"""
from __future__ import annotations

import statistics
import sys
import threading
import time
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from eval_brain import view  # noqa: E402

from walkie.brain import Brain, for_speech, load_prompt  # noqa: E402
from walkie.claude_live import LiveClaude  # noqa: E402
from walkie.config import Config  # noqa: E402
from walkie.stt import make_listener  # noqa: E402
from walkie.tts import make_voice  # noqa: E402

PHRASES = ["What's the backend doing?", "Did the docs session ask me anything?", "How are things overall?"]
RATE = 16000
FRAME = RATE * 2 // 50  # 20 ms of 16-bit audio, as the microphone gives it
TAIL_S = 3.0  # silence after the phrase: Scribe closes it after 0.8 s of it
QUIET = 500  # a 16-bit sample under this is no longer the words (about -36 dBFS)
SAID_S = 30.0


def main(rounds: int = 1) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    config = Config.load()
    if not config.elevenlabs_key or not config.claude_exe():
        print("Needs ELEVENLABS_API_KEY and Claude Code, signed in with your Claude subscription (`walkie doctor`).")
        return 2
    voice = make_voice(config)
    system = load_prompt(config.home, config.name, voice.tags)
    model = LiveClaude(config.home / "brain-measure", config.claude_exe, model=config.brain_model,
                       voice=voice.stream, clean=lambda text: for_speech(text, None, tags=voice.tags))
    kept = config.home / "measure"
    kept.mkdir(parents=True, exist_ok=True)
    spoken = {phrase: b"".join(voice.speech(phrase)) for phrase in PHRASES}  # the «user», in walkie's own voice
    rows = []
    try:
        for n, phrase in enumerate([p for p in PHRASES for _ in range(rounds)], 1):
            brain = Brain(model, system, tags=voice.tags)
            model.warm()  # the wake word
            text, stopped, heard = hear(config, spoken[phrase])
            if not text:
                print(f"✗ «{phrase}»: Scribe heard nothing")
                continue
            asked = time.monotonic()
            decision = brain.decide(text, view(), called=True)
            first = time.monotonic()
            sound, audio, said = say(voice, decision)
            if audio:
                keep(kept / f"{n:02d}.wav", audio)
            row = {"text": heard - stopped, "brain": first - asked,
                   "voice": (sound - first) if sound else None, "all": (sound - stopped) if sound else None}
            rows.append(row)
            acts = ", ".join(f"{a.kind}:{a.session or ''}" for a in decision.actions)
            print(f"«{phrase}» → heard «{text}» → {said[:80]!r} [{acts}]\n"
                  f"   text {row['text']:.2f} s · brain {row['brain']:.2f} s · "
                  + (f"voice {row['voice']:.2f} s · you stop → first sound {row['all']:.2f} s" if sound
                     else "no sound"))
            model.close()
    finally:
        model.close()
    if rows:
        print(f"\nmedians of {len(rows)}: " + " · ".join(
            f"{name} {statistics.median(r[name] for r in rows if r[name] is not None):.2f} s"
            for name in ("text", "brain", "voice", "all") if any(r[name] is not None for r in rows)))
    return 0


def hear(config: Config, pcm: bytes) -> tuple[str, float, float]:
    """The phrase into Scribe at the pace of speech, then silence: its text, when the words ended, when the text
    came."""
    listener = make_listener(config, ["Backend API", "Docs", "Codex", config.name])
    listener.open()
    try:
        start = time.monotonic()
        audio = pcm + bytes(int(TAIL_S * RATE * 2))
        stopped = start + words_end(pcm) / (RATE * 2)
        for at in range(0, len(audio), FRAME):
            time.sleep(max(0.0, start + at / (RATE * 2) - time.monotonic()))
            listener.push(audio[at:at + FRAME])
            if listener.result() is not None:
                return listener.result() or "", stopped, time.monotonic()
        deadline = time.monotonic() + 3.0
        while listener.result() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        return listener.result() or "", stopped, time.monotonic()
    finally:  # as the radio does: the text goes on while the socket closes
        threading.Thread(target=listener.close, name="stt-close", daemon=True).start()


def words_end(pcm: bytes) -> int:
    """Where the words end in ``pcm``, in bytes: the voice's own quiet after them is not counted as talking."""
    loud = np.flatnonzero(np.abs(np.frombuffer(pcm, dtype=np.int16).astype(np.int32)) > QUIET)
    return (int(loud[-1]) + 1) * 2 if loud.size else len(pcm)


def say(voice, decision) -> tuple[float | None, bytes, str]:
    """The answer as the radio says it: words through the socket opened with the question (the plain way when it
    gave none), a decision's words the plain way. When its first sound came, the sound, the words."""
    first, audio = None, bytearray()

    def take(chunks) -> None:
        nonlocal first
        for chunk in chunks:
            if chunk and first is None:
                first = time.monotonic()
            audio.extend(chunk)

    speech = decision.stream
    if speech is not None:
        if speech.stream is not None:
            try:
                take(speech.stream.chunks(threading.Event()))
            except Exception as error:  # noqa: BLE001 - as the radio: the words go the plain way
                print(f"   the socket gave no sound ({error}): the plain way")
            finally:
                speech.stream.close()
        said = speech.text(SAID_S)
        if first is None and said:
            take(voice.speech(for_speech(said, tags=voice.tags)))
        return first, bytes(audio), said
    if decision.say:
        take(voice.speech(for_speech(decision.say, tags=voice.tags)))
    return first, bytes(audio), decision.say


def keep(path: Path, audio: bytes) -> None:
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(audio)


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 1))
