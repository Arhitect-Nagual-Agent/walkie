"""The radio: the loop that ties the ears, the brain, the voice and the hands together.

    idle ──«Hey Jarvis»──▶ listen ──▶ think ──▶ speak + act ──▶ open line (no wake word needed) ──┐
     ▲                                                                                            │
     └───────────────────────────────── silence ◀────────────────────────────────────────────────┘

While idle, walkie says on its own what changed in your sessions — «Backend is done», «Docs is waiting for you» —
one piece of news at a time, and leaves the line open a few seconds for your answer. You can talk over it: it stops
and listens.

The brain's answer is said while the brain writes it: its words go into ElevenLabs' socket, and the sound plays as it
comes. Talk over it and it stops; the brain remembers only what you heard.

Audio goes to the cloud only while you are talking to walkie: the wake word is heard on your machine, and a phrase
is streamed to the speech recognition from the moment your voice rises above the room's noise — and closed again
within seconds when no words come (a cough, a keyboard).

A question walkie asked you («Send that to Docs?», «What should I tell Docs?») lives only in its own conversation:
once the line closes, it is gone, and the next «Hey Jarvis…» starts fresh.
"""
from __future__ import annotations

import collections
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from walkie import lang
from walkie.audio import BYTES_PER_S, rms
from walkie.brain import MODEL_SAID, SPOKEN_CHARS, Action, Decision, View, digest, for_speech, names_of
from walkie.hands import called_name
from walkie.sessions import ASKING, Event, Session, permission_words

if TYPE_CHECKING:
    from walkie.speech import Speech

log = logging.getLogger("walkie")

POLL_S = 1.0  # the sessions are looked at this often
ACK_S = 0.8  # after the wake word, this much silence and walkie says «Yes?»
FIRST_WAIT_S = 8.0  # …then waits this long for your words
OPEN_LINE_S = 12.0  # after an answer, you may go on without the wake word for this long
NEWS_LINE_S = 8.0  # …and this long after news
NO_WORDS_S = 3.0  # the recognition heard no words in this long: it was noise — closed, nothing said
MAX_PHRASE_S = 60.0
# «take a note for docs» (0.3.0, the radio's): the next phrase is a dictation — it ends at a pause this long, or here
DICTATION_SILENCE_S, MAX_DICTATION_S = 2.5, 300.0
RESULT_WAIT_S = 4.0  # after you stop, the recognition's text comes within this
FILLER_S = 2.5  # thinking longer than this, walkie says it is on it
MAX_SAY_S = 120.0  # no phrase plays longer: a stuck audio device must not hang the radio
SPEECH_WAIT_S = 15.0  # the brain's words its socket did not say are waited for this long, whole, then said
CONFIRM_S = 60.0
NEWS_MAX_AGE_S = 600.0
PREROLL_FRAMES = 8  # 0.64 s before your voice rose are sent too — the start of the first word
SPEECH_FRAMES = 2  # frames above the threshold in a row that make speech
BARGE_FRAMES = 4  # …and that cut walkie short while it speaks
MIN_SPEECH_RMS = 400.0
NOISE_FACTOR = 3.0
IDLE_PACE_S, TALK_PACE_S = 5.0, 1.0  # how often the Claude Code plugins ask for work
# «yes» is the whole answer — yes-words and polite words only: «okay never mind», «да нет, не надо» are no «yes»
_YES_WORD = (r"(?:yes|yeah|yep|yup|sure|ok|okay|do it|send it|go ahead|go|да|ага|угу|давай|отправляй|отправь|конечно"
             + lang.alternatives("yes") + ")")  # 0.3.0: every language's (walkie.lang)
_POLITE = r"(?:please|thanks|thank you|now|пожалуйста|спасибо|сейчас" + lang.alternatives("polite") + ")"
YES = re.compile(rf"^\W*{_YES_WORD}(?:\W+(?:{_YES_WORD}|{_POLITE}))*\W*$", re.I)
# a «no» drops walkie's question: in English and Russian at the start of the answer; in another language as the whole
# answer — «nie zapomnij…», «ne touche pas…» are dictations, not a «no»
_NO_WORD = "(?:" + lang.alternatives("no")[1:] + ")"
CANCEL = re.compile(r"^\W*(?:no|nope|cancel|never ?mind|forget it|нет|отмена|не надо|забей)\b"
                    rf"|^\W*{_NO_WORD}(?:\W+(?:{_NO_WORD}|{_POLITE}))*\W*$", re.I)
# a text that went into a session a moment ago goes again only when you ask for it again (the radio walkie grew from,
# 30.11: a cut «to the backend» made the model send the same text once more, and it was asked about)
AGAIN = re.compile(r"\b(?:again|once more|ещ[её] раз|снова|повтор\w*|заново)\b", re.I)
# A sentence ends at «.», «!» or «?» followed by a space or the end — not at the dot of «api.md» or «docs.git» (the
# video's VS Code run, 28.11: «docs is waiting for you: git)?»); markdown closing it stays with it
SENTENCE = re.compile(r"(?:[^.!?]|[.!?]+(?![\s*_)\]\"'»”]|$))*[.!?]+[*_)\]\"'»”]*")
# a file path in code, with the parentheses around it: not something to read out loud
SPOKEN_PATH = re.compile(r"\s*\(\s*`[^`]*[\\/][^`]*`\s*\)|\s*`[^`]*[\\/][^`]*`")
# 0.3.0, batch 3 — the radio's short phrases, done at once without the model: the phrase whole, never a word in one
QUIET_S = 3600.0  # «be quiet»: walkie's own news is held this long (the brain still gets it)
UNDO_S = 60.0  # «stop / not that» this soon after a send stops the turn that text started
SENT = ("Sent to", "Queued for")  # the hands' words for a text that went in
RETRY_S = 120.0
PIECE_CHARS = 900  # «read it word for word» says this much at a time, at a sentence's end; «next» for more
MORE = " Say next for more."
# a path is said by its file name (the radio's): «C:\walkie-demo\api\app.py» is «app.py»
PATHLIKE = re.compile(r"(?:[A-Za-z]:)?[\\/](?:[\w.-]+[\\/])+([\w.-]+)")
# the refusals that pass (the radio's: you were typing, VS Code was not in front, a tab did not come up, nobody took
# it) — never «took it and said nothing»: that one may have gone through, and must not go twice
TRANSIENT = re.compile(r"you're typing|I don't see a VS Code window|couldn't bring VS Code to the front|"
                       r"VS Code left the front|VS Code did not answer|did not come up|the session did not answer")
LOCAL = {kind: re.compile(pattern) for kind, pattern in {
    "quiet": r"(?:be |keep |stay )?quiet(?: please)?|shush|hush|shut up|mute yourself|тихо|помолчи|замолчи|молчи|"
             r"не мешай",
    "speak": r"you can (?:talk|speak)(?: again| now)?|(?:talk|speak) again|можешь говорить|говори(?: снова| опять)?",
    "there": r"(?:are )?you (?:still )?(?:there|here)|can you hear me|do you hear me|ты (?:здесь|тут)|тут|"
             r"(?:ты )?(?:меня )?слышишь(?: меня)?|ты на связи",
    "repeat": r"repeat(?: that| it| please)?|say (?:that |it )?again|what did you (?:just )?say|come again|"
              r"повтори(?: еще раз| пожалуйста)?|что ты сказал|не расслышал",
    "go_on": r"go on|continue|keep going|carry on|next|продолжай|дальше|дочитай|договори",
    # file access closed by voice — opened only from the keyboard (`walkie files on`): no phrase opens it
    "files_off": r"(?:close|turn off|shut off|stop) (?:my )?file access|(?:закрой|выключи|отключи|запрети) доступ к "
                 r"файлам",
    # walkie's own brain on another model, kept for the next start: a phrase, not the model's tool — a brain on a
    # model that does not answer (one your plan lacks) could not be asked to move back
    "brain": r"(?:(?:now |from now on )?think (?:on|with|in|using)|(?:switch|change|move|put) (?:your (?:brain|model)|"
             r"yourself) (?:to|on|onto)|(?:теперь |сам )?думай на|переключись на|(?:переключи|смени|поменяй) (?:свой "
             r"мозг|свою модель|себя) на) (?P<model>opus|sonnet|haiku|fable|опус\w*|соннет\w*|сонет\w*|хайку|фейбл\w*)"
             r"(?: please| пожалуйста)?",
    # a dictation for a session (the one named, or the one just talked about, or the only one): «Go ahead.», then the
    # next phrase — long, ended by a long pause — goes into it whole
    "dictate": r"(?:take a note|take dictation|let me dictate|i'll dictate|dictate|запоминай текст|записывай(?: текст| "
               r"сообщение)?|сейчас продиктую|диктую)(?: (?:to|for|для) (?P<name>.+))?",
    # a session's last message as it is, in pieces (the session by name, or the one just talked about, or the only one)
    "verbatim": r"(?:read (?:me )?(?:it |that )?(?:out )?(?:word for word|verbatim|in full|whole)|прочитай (?:мне )?"
                r"(?:дословно|целиком|слово в слово)|читай (?:дословно|целиком))(?: (?P<name>.+))?",
    # within RETRY_S of a refusal for a passing reason (TRANSIENT): what was refused, again. «ещё раз» alone is AGAIN
    "retry": r"try again|try it again|retry|попробуй (?:еще раз|снова|опять)|еще раз попробуй|повтори попытку",
    # right after a send only (UNDO_S): it stops the turn that text started; at any other time it goes to the model
    "undo": r"stop|stop it|wait|no wait|not that|cancel (?:that|it)|why did you send (?:that|it)|стой|стоп|не то|"
            r"отмени|зачем ты отправил",
    "end": r"that'?s all(?: thanks| thank you)?|over and out|bye|goodbye|thanks|thank you|thanks bye|отбой|спасибо|"
           r"пока|все спасибо|отключись|хватит|свободен",
}.items()}  # «ё» is matched as «е»: the phrase is read so too
MORE_LOCAL = lang.phrases()  # 0.3.0, batch 5: the same phrases in every other language (walkie.lang)
ACK, FILLER = "Yes?", "One sec."
FILES_OFF_SAID = "File access is off. Only the keyboard turns it back on: walkie files on."
About = tuple[str, str, str]  # what news is about: «asking» / «waiting» / «done», the session, the call asked for
NO_BRAIN = "My brain isn't answering right now, so I did nothing."
NO_LIMIT = "My Claude subscription has hit its limit, so I did nothing."  # said as what it is, not as a failure
DEAF = "I couldn't hear that — the speech recognition failed. Say it again?"


class Radio:
    def __init__(self, *, mic, speaker, wake, listener, voice, brain, watchers, link, hands, senior=None,
                 name: str = "Jarvis", wake_threshold: float = 0.5, barge_in: bool = True,
                 open_line_s: float = OPEN_LINE_S, ack: str = ACK, filler: str = FILLER,
                 senior_dirs: tuple = (), clock=time.time, lookup=None, teller=None, language: str = "") -> None:
        """``listener(keyterms)`` makes a fresh speech-to-text for one phrase; ``lookup`` — what reads your files
        (walkie.lookup: «close file access» shuts it); the rest are walkie's parts."""
        self.mic, self.speaker, self.wake, self.listener, self.voice = mic, speaker, wake, listener, voice
        self.lookup = lookup if lookup is not None else getattr(brain, "lookup", None)  # one, the brain's
        self.brain, self.watchers, self.link, self.hands, self.senior = brain, watchers, link, hands, senior
        self.name, self.threshold, self.barge_in, self.clock = name, wake_threshold, barge_in, clock
        self.open_line_s, self.ack, self.filler = open_line_s, ack, filler
        self.senior_dirs = tuple(Path(p) for p in senior_dirs)
        self.teller = teller  # a finished turn retold in a sentence (walkie.reader.Teller); None — by its first words
        self.speaks = language  # WALKIE_LANGUAGE: walkie's own words are said in it until a phrase is heard in another
        self.sessions: list[Session] = []
        self._closed: list[Session] = []
        self._threads: list[tuple[str, str]] = []
        self._news: collections.deque[tuple[float, str, About | None]] = collections.deque()
        self._news_lock = threading.Lock()
        self._pending: tuple[Action, float, str] | None = None  # what waits for your «yes», since when, your words
        self._dictating: tuple[Action, float] | None = None
        self._floor = collections.deque(maxlen=125)  # 10 s of the room's loudness
        self._recent = collections.deque(maxlen=PREROLL_FRAMES)
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="think")
        self._stop = threading.Event()
        self._last_said = ""  # «repeat» (0.3.0)
        self._cut_speech: Speech | None = None  # the brain's words you cut: «go on» says them from that sentence
        self._quiet_until = 0.0  # «be quiet»
        self._sent_to: tuple[str, str, float] | None = None  # the session a text just went into: its id, name, when
        self._refused: tuple[Action, str, float] | None = None  # refused for a passing reason: «try again» repeats it
        self._verbatim: list[str] | None = None  # what is left of «read it word for word»; None — none is being read
        self._topic = ""  # the session last acted on or told about: «read it word for word» with no name reads it
        self._long_phrase = False  # the next phrase is a dictation: a long pause ends it (DICTATION_SILENCE_S)
        self._language = ""  # what your last phrase was heard in (0.3.0: the brain asks first in a language it can't check)

    # --- the loops ---

    def run(self) -> None:
        threading.Thread(target=self._watch, name="watch", daemon=True).start()
        self.link.pace_s = IDLE_PACE_S
        self.mic.start()
        try:
            while not self._stop.is_set():
                self.step()
        finally:
            self.mic.stop()
            self.brain.close()  # its Claude Code session goes with walkie

    def stop(self) -> None:
        self._stop.set()

    def state(self) -> dict:
        """What `walkie status` tells of the walkie that runs (walkie.link: walkie's own command line, 0.3.0)."""
        return {"sessions": len(self.sessions), "files": self.lookup is None or self.lookup.files_open(),
                "brain": str(getattr(self.brain, "thinks_on", "") or ""),
                "quiet_min": max(0, -int((self.clock() - self._quiet_until) // 60))}

    def step(self) -> None:
        """One idle moment: a frame for the wake word, or news to say."""
        frame = self.mic.read(0.5)
        if frame is not None:
            self._hear(frame)
            if self.wake.feed(frame) >= self.threshold:
                log.info("wake word")
                self.wake.reset()
                self.conversation()
                return
        if self._news and not self._speaking_now():
            self._say_news()

    def _watch(self) -> None:
        while not self._stop.is_set():
            try:
                self.poll()
            except Exception:  # noqa: BLE001 - the eyes must not die of one bad file
                log.exception("watching the sessions failed")
            self._stop.wait(POLL_S)

    def poll(self) -> None:
        """The sessions, what changed in them, and what their plugins reported — read here, off the main thread."""
        now = self.clock()
        told = self.link.events()  # first: the sessions read next already hold what the plugins told
        sessions, events = self.watchers.poll(now)
        self.sessions = sessions
        self._closed = list(self.watchers.closed(now))
        self._threads = list(self.watchers.threads())
        for event in events:
            if event.kind == "done" and self.teller is not None and event.session.last_text:
                threading.Thread(target=self._retell, args=(event,), name="retell", daemon=True).start()
            else:
                self._tell(news_of(event), about=(event.kind, event.session.id, ""))
        for event in told:
            session = next((s for s in sessions if s.id == event.get("session")), None)
            title = session.title if session and session.title else "A session"
            if event.get("kind") == "waiting":
                action = str(event.get("action") or "")
                if action.split(" ")[0] in ASKING:  # a question: its transcript tells it already («… is waiting for you»)
                    continue
                self._tell(f"{title} needs your permission {permission_words(action)}.",
                           about=("asking", str(event.get("session") or ""), action))
            elif event.get("kind") == "dropped":  # «Queued» was said; it never started — say so
                reason = str(event.get("reason") or "no reason given").rstrip(".")
                self._tell(f"{title} didn't take your task: {reason}.")

    # --- a conversation ---

    def conversation(self, called: bool = True, wait_s: float = FIRST_WAIT_S, ack: bool = True) -> None:
        """Your phrases until you are done: the first within ``wait_s`` (with «Yes?» if you pause after the wake
        word), the next ones without the wake word while the line is open."""
        self.link.pace_s = TALK_PACE_S
        if called:  # you are about to speak: the brain gets ready while you do
            self.brain.ready()
        try:
            words = self.listen(wait_s, ack=ack)
            silent = deaf = 0
            while words is not None and not self._stop.is_set():
                if words == "":
                    deaf += 1
                    self.say(DEAF)
                    if deaf >= 2:  # the recognition keeps failing: don't loop on it
                        break
                else:
                    deaf = 0
                    end, quiet = self.respond(words, called)
                    if end:
                        break
                    silent = silent + 1 if quiet else 0
                    if silent >= 2:  # twice in a row the words were not for walkie
                        break
                called = False
                words = self.listen(self.open_line_s, ack=False)
        finally:
            self._pending = self._dictating = None  # a question lives only in its own conversation
            self.link.pace_s = IDLE_PACE_S
            self.mic.drain()
            self.wake.reset()

    def respond(self, words: str, called: bool) -> tuple[bool, bool]:
        """Answers one phrase. Returns (the conversation ends, walkie stayed silent)."""
        now = self.clock()
        words = without_name(words, self.name)
        forced = self._forced(words, now)
        if forced is not None:
            self.brain.remember(now, words, forced)
            if forced:
                self.say(forced)
            return False, False
        local = self._local(words)
        if local is None and (tail := after_name(words, self.name)):  # «…, Jarvis, are you there?» (the radio's)
            local = self._local(tail)
        if local is not None:  # «are you there?», «repeat», «go on», «be quiet», «thanks» — no model asked
            said, end = local
            self.brain.remember(now, words, said)
            self.say(said, whole=True)  # short — or a piece read word for word, said as it is
            return end, False
        decision = self.think(words, called)
        said, end = self.act(decision, words)  # a tab it read is shown before its words
        if decision.stream is not None:  # its words, still being written: said as they come
            said = self.say_speech(decision.stream, said)
            self.brain.remember(now, words, said, decision.stream.heard)  # cut: what you heard of its words
            return end, False
        self.brain.remember(now, words, said)
        if said:
            self.say(said)
        return end, not said and not decision.actions

    def _forced(self, words: str, now: float) -> str | None:
        """Your answer to walkie's own question, done without asking the model: the text dictated for X, or a plain
        «yes» to «Send that to X?». Anything else drops the question and goes to the model."""
        if self._dictating is not None:
            action, at = self._dictating
            self._dictating = None
            if now - at <= CONFIRM_S:
                if CANCEL.match(words):
                    return "Okay, dropped."
                said = self.hands.do(replace(action, text=words), self.sessions)
                self._sent(action, said)
                self._refusal(replace(action, text=words), words, said)
                return said
        if self._pending is not None:
            action, at, asked = self._pending
            self._pending = None
            if now - at <= CONFIRM_S and YES.match(words):
                return self._do(action, asked)
        return None

    def _local(self, words: str) -> tuple[str, bool] | None:
        """One of the radio's short phrases, whole (0.3.0, batch 3): (what to say, the conversation ends); None for
        anything else — that goes to the model."""
        phrase = " ".join(re.sub(r"[^\w\s']", " ", words.lower().replace("’", "'").replace("ё", "е")).split())
        kind, match = next(((k, m) for k, pattern in [*LOCAL.items(), *MORE_LOCAL] if (m := pattern.fullmatch(phrase))),
                           (None, None))
        if kind == "verbatim":
            session = self._session_named(match.group("name") or "")
            if session is None:
                return "Which session? Say «read it word for word» and its name.", False
            if not session.last_text:
                return f"{session.title or 'That session'} has said nothing yet.", False
            self._verbatim = pieces(PATHLIKE.sub(r"\1", for_speech(session.last_text, None, tags=False)))
            return self._piece(), False
        if kind == "go_on" and self._verbatim is not None:
            return self._piece(), False
        if kind == "files_off":
            if self.lookup is None:
                return "I don't look into your files here.", False
            self.lookup.close_files()
            return FILES_OFF_SAID, False
        if kind == "brain":
            use = getattr(self.brain, "use", None)
            model = next(m for m, said in MODEL_SAID.items() if re.search(said, match.group("model")))
            return (use(model) if use is not None else "I can't change my own model here."), False
        if kind == "dictate":
            session = self._session_named(match.group("name") or "")
            if session is None:
                return "For which session? Say «take a note for» and its name.", False
            self._dictating = (Action("send", session.id, session.title or session.id[:8]), self.clock())
            self._long_phrase = True
            return "Go ahead.", False
        if kind == "quiet":
            self._quiet_until = self.clock() + QUIET_S
            return "Okay, I'll keep quiet for an hour.", True
        if kind == "speak":
            self._quiet_until = 0.0
            return "Okay, I'm talking again.", False
        if kind == "there":
            return "I'm here.", False
        if kind == "repeat":
            return self._last_said or "I haven't said anything yet.", False
        if kind == "go_on":
            rest, self._cut_speech = (self._cut_speech.rest() if self._cut_speech is not None else ""), None
            return rest or "There's nothing left of it.", False
        if kind == "retry":
            refused, self._refused = self._refused, None
            if refused is None or self.clock() - refused[2] > RETRY_S:
                return None
            action, asked = refused[0], refused[1]
            said = self._do(action, asked)
            self._sent(action, said)
            self._refusal(action, asked, said)  # refused again for a passing reason: it may be tried once more
            return said, False
        if kind == "undo":
            sent, self._sent_to = self._sent_to, None
            if sent is None or self.clock() - sent[2] > UNDO_S:
                return None  # «stop» with nothing just sent: the model's to work out
            return self.hands.do(Action("stop", sent[0], sent[1]), self.sessions), False
        if kind == "end":
            return "Over.", True
        return None

    def _piece(self) -> str:
        """The next piece of «read it word for word», with «Say next for more» while any is left."""
        if not self._verbatim:  # read to its end: the next «go on» is an ordinary one
            self._verbatim = None
            return "That's the end of it."
        piece = self._verbatim.pop(0)
        return piece + (MORE if self._verbatim else "")

    def _session_named(self, name: str) -> Session | None:
        """The session «read it word for word» means: the one named; else the one just talked about; else the only one
        that said anything."""
        if name:
            said = {w[:5] for w in re.findall(r"\w{3,}", name)}
            hits = [s for s in self.sessions if said & {w[:5] for w in re.findall(
                r"\w{3,}", f"{s.title} {Path(s.cwd).name if s.cwd else ''}".lower())}]
            return hits[0] if len(hits) == 1 else None
        topic = next((s for s in self.sessions if s.id == self._topic), None)
        if topic is not None:
            return topic
        spoke = [s for s in self.sessions if s.last_text]
        return spoke[0] if len(spoke) == 1 else None

    def _refusal(self, action: Action, words: str, said: str) -> None:
        """An action refused for a passing reason: «try again» within RETRY_S repeats it (0.3.0)."""
        if TRANSIENT.search(said):
            self._refused = (action, words, self.clock())

    def _sent(self, action: Action, said: str) -> None:
        """A text went into a session: «stop / not that» next stops the turn it started (0.3.0). Any action on a session
        makes it the one talked about."""
        if action.session:
            self._topic = action.session
        if action.kind == "send" and said.startswith(SENT):
            self._sent_to = (action.session, action.name, self.clock())

    def think(self, words: str, called: bool) -> Decision:
        future = self._pool.submit(self.brain.decide, words, self.view(), called)
        try:
            try:
                return future.result(timeout=FILLER_S)
            except FutureTimeout:
                self.say(self.filler, interruptible=False)  # a slow model is covered, not left as silence
                return future.result()
        except Exception:  # noqa: BLE001
            log.exception("the brain failed")
            return Decision(ok=False)

    def act(self, decision: Decision, words: str = "") -> tuple[str, bool]:
        if not decision.ok:
            return (NO_LIMIT if decision.limited else NO_BRAIN), False
        said, end = [decision.say] if decision.say else [], False
        again = bool(AGAIN.search(words))
        confirm = decision.confirm
        if confirm is not None and self._just_sent(confirm, again):
            said, confirm = [f"Already sent that to {called_name(confirm.name)}."], None  # its question goes unasked
        for action in decision.actions:
            if action.kind == "end":
                end = True
            elif self._just_sent(action, again):
                said.append(f"Already sent that to {called_name(action.name)}.")
            else:
                said.append(self._do(action, words))
                self._sent(action, said[-1])
                self._refusal(action, words, said[-1])
        if confirm is not None:
            self._pending = (confirm, self.clock(), words)
        if decision.dictate is not None:
            self._dictating = (decision.dictate, self.clock())
        return " ".join(s for s in said if s), end

    def _do(self, action: Action, words: str = "") -> str:
        """``words`` — what you said that the action came of: the senior gets them beside the brain's question."""
        return self.ask_senior(action.text, words) if action.kind == "senior" else self.hands.do(action, self.sessions)

    def _just_sent(self, action: Action, again: bool) -> bool:
        """A text to a session that went into it a moment ago, and you did not ask for it again."""
        return action.kind == "send" and not again and self.hands.sent_lately(action)

    def ask_senior(self, question: str, words: str = "") -> str:
        if self.senior is None:
            return "The senior is off — set WALKIE_SENIOR=1 and install Claude Code."
        view = self.view()
        files = self.lookup is None or self.lookup.files_open()  # «close file access» holds the senior too (0.3.0)
        folders = ({Path(s.cwd) for s in view.sessions if s.cwd} | set(self.senior_dirs)) if files else set()
        folders |= {Path(s.path).parent for s in view.sessions if s.path}  # their transcripts: what they said
        busy = self.senior.ask(question, digest(view, names_of(view)), sorted(folders),
                               done=lambda said: self._tell(said, first=True), words=words)
        return busy or "I asked the senior. I'll tell you when it answers."

    def view(self) -> View:
        status = getattr(self.senior, "status", None)  # what the senior is busy with (a senior of your own may not say)
        errands = getattr(self.hands, "errands", None)  # what you asked each session (walkie.errands)
        return View(self.sessions, self.clock(), self._closed, self._threads, self.link.tabs(), self._language,
                    status() if status is not None else "", errands.recent() if errands is not None else {})

    # --- ears ---

    def listen(self, wait_s: float, ack: bool) -> str | None:
        """Your next phrase as text; None when you said nothing within ``wait_s``; "" when recognition failed."""
        started = time.monotonic()
        acked = not ack
        loud = 0
        while time.monotonic() - started < wait_s and not self._stop.is_set():
            if not acked and time.monotonic() - started >= ACK_S:
                acked = True
                self.say(self.ack, interruptible=False)
                started = time.monotonic()
            frame = self.mic.read(0.2)
            if frame is None:
                continue
            speech = rms(frame) > self._speech_level()
            self._hear(frame, speech)
            loud = loud + 1 if speech else 0
            if loud >= SPEECH_FRAMES:
                text = self._transcribe(list(self._recent))
                if text is not None:
                    return text
                loud = 0  # it was noise: the line stays open for what's left of it
        return None

    def _transcribe(self, preroll: list[np.ndarray]) -> str | None:
        """The phrase as text; None when no words came (noise); "" when the recognition failed."""
        names = [s.title for s in self.sessions if s.title][:40]
        long, self._long_phrase = self._long_phrase, False  # «take a note»: this phrase is a dictation (0.3.0)
        limit = MAX_DICTATION_S if long else MAX_PHRASE_S
        listener = self.listener([self.name, *names], DICTATION_SILENCE_S) if long else self.listener([self.name, *names])
        try:
            listener.open()
        except Exception:  # noqa: BLE001
            log.exception("the speech recognition did not open")
            return ""
        try:
            for frame in preroll:
                listener.push(frame.tobytes())
            started = time.monotonic()
            committed = False
            while True:
                text = listener.result()
                if text is not None:
                    if text:
                        log.debug("heard: %s", text)
                        self._language = str(getattr(listener, "language", "") or "")
                        return text
                    return "" if listener.failed else None
                frame = self.mic.read(0.2)
                if frame is not None:
                    listener.push(frame.tobytes())
                elapsed = time.monotonic() - started
                if elapsed >= NO_WORDS_S and not listener.heard():
                    return None  # a cough, a keyboard: no words — the stream is closed, nothing is said
                if elapsed >= limit and not committed:
                    listener.commit()
                    committed = True
                if elapsed >= limit + RESULT_WAIT_S:
                    return "" if listener.failed else None
        finally:  # closing its socket takes a quarter of a second (02.12): the phrase goes on to the brain meanwhile
            threading.Thread(target=listener.close, name="stt-close", daemon=True).start()

    def _hear(self, frame: np.ndarray, speech: bool | None = None) -> None:
        level = rms(frame)
        self._recent.append(frame)
        if not speech:
            self._floor.append(level)

    def _speech_level(self) -> float:
        floor = float(np.median(self._floor)) if self._floor else 0.0
        return max(MIN_SPEECH_RMS, NOISE_FACTOR * floor)

    def _speaking_now(self) -> bool:
        return bool(self._recent) and rms(self._recent[-1]) > self._speech_level()

    # --- voice ---

    def say(self, text: str, interruptible: bool = True, whole: bool = False) -> bool:
        """Says ``text``; False when you talked over it (it stopped at once). ``whole`` — not cut near SPOKEN_CHARS, as
        an answer is: a piece of «read it word for word» is said as it is."""
        own = text in (self.ack, self.filler)  # not what «repeat» says again (0.3.0)
        text = for_speech(lang.speak(text, self._language or self.speaks), None if whole else SPOKEN_CHARS,
                          tags=self.voice.tags)  # walkie's own phrases in your language (0.3.0)
        if not text:
            return True
        if not own:
            self._last_said = text
        log.info("saying %d chars", len(text))
        return self._play(lambda: self.voice.speech(text), threading.Event(), interruptible)

    def say_speech(self, speech: Speech, before: str = "") -> str:
        """The brain's words as it writes them, after walkie's own (``before``): its socket's sound as ElevenLabs
        makes it. A socket that gave no sound — or no socket — has the words said whole the plain way; one that
        dropped in the middle, the rest of them. Your voice over it stops the sound and closes the socket. Words that
        broke off (its Claude Code ended, its words stopped) are followed by NO_BRAIN — not left as a silence. Returns
        what you heard: all of it, or the words begun by the moment you spoke."""
        before = for_speech(before, tags=self.voice.tags)
        halt, given = threading.Event(), [0]  # your voice; the sound of ``before``

        def chunks():
            for chunk in self.voice.speech(before) if before else ():
                given[0] += len(chunk)
                yield chunk
            stream, sounded = speech.stream, False
            if stream is not None:
                try:
                    for chunk in stream.chunks(halt):
                        sounded = True
                        yield chunk
                except Exception as error:  # noqa: BLE001 - the socket's failure: the words go the plain way
                    log.warning("the voice's socket gave no sound (%s): the answer is said the plain way", error)
                    stream.close()
                if halt.is_set() or (sounded and not stream.broken):
                    return
            text = speech.text(SPEECH_WAIT_S)
            if sounded:  # the connection dropped: what follows the characters ElevenLabs made is said the plain way
                text = _after(text, stream.spoken(float("inf")))
                log.warning("the voice's socket broke off: %s", "the rest is said the plain way" if text else
                            "what it had made is not known, no more is said")
            if text and not halt.is_set():
                yield from self.voice.speech(text)

        log.info("saying the brain's words as it writes them")
        if self._play(chunks, halt):
            said = " ".join(part for part in (before, speech.text(0)) if part)
            if speech.failed:
                log.warning("the brain broke off in the middle of its words")
                self.say(NO_BRAIN)
                said = f"{said.rstrip()} {NO_BRAIN}".strip()
            self._last_said, self._cut_speech = said, None
            return said
        heard = speech.cut(max(0.0, self.speaker.played_s - given[0] / BYTES_PER_S))  # nothing more is said
        self._last_said = " ".join(part for part in (before, speech.text(0)) if part)
        self._cut_speech = speech  # «go on»: from the sentence your voice cut it in
        return " ".join(part for part in (before, heard) if part)

    def _play(self, chunks, halt: threading.Event, interruptible: bool = True) -> bool:
        """Plays what ``chunks()`` gives; False when you talked over it (it stopped at once, ``halt`` set)."""
        finished: list[bool] = []

        def play() -> None:
            try:
                finished.append(self.speaker.play(chunks()))
            except Exception as error:  # noqa: BLE001 - said in the log plainly; the radio goes on
                log.error("the voice failed: %s — check ELEVENLABS_API_KEY and WALKIE_VOICE", error)
                finished.append(True)

        player = threading.Thread(target=play, name="voice", daemon=True)
        player.start()
        self.mic.drain()
        loud = 0
        deadline = time.monotonic() + MAX_SAY_S
        while player.is_alive():
            if time.monotonic() > deadline:  # the audio device hangs: give up the phrase, not the radio
                log.warning("a phrase played longer than %.0f s: cut", MAX_SAY_S)
                halt.set()
                self.speaker.cut()
                return True
            frame = self.mic.read(0.1)
            if frame is None or not (interruptible and self.barge_in):
                continue
            loud = loud + 1 if rms(frame) > self._speech_level() * 1.5 else 0
            self._recent.append(frame)
            if loud >= BARGE_FRAMES:
                log.info("talked over: stopping")
                halt.set()
                self.speaker.cut()
                player.join(2.0)
                return False
        player.join()
        self.mic.drain()  # what the mic heard was walkie's own voice
        return True

    def _retell(self, event: Event) -> None:
        """A finished turn told by what it did — a sentence of the teller's (0.3.0, the radio's: Haiku on your plan) —
        not by its first words; by them when the teller has no answer. Off the watch's thread: a slow answer holds
        no session's news."""
        title = event.session.title or ("Codex" if event.session.kind == "codex" else "A session")
        try:
            said = self.teller.ask(title, event.session.last_text)
        except Exception:  # noqa: BLE001 - its news is told all the same
            log.exception("a finished turn was not retold")
            said = None
        self._tell(f"{title} is done: {said}" if said else news_of(event), about=(event.kind, event.session.id, ""))

    def _tell(self, text: str, first: bool = False, about: About | None = None) -> None:
        """News to say at the next quiet moment; ``about`` — what has to stay true for it to be said then."""
        if text:
            with self._news_lock:
                (self._news.appendleft if first else self._news.append)((self.clock(), text, about))

    def _say_news(self) -> None:
        """The oldest piece of news, alone — the rest wait for the next quiet moment. News waits out a conversation:
        what stopped being true meanwhile (still_true) is dropped, never said; nothing else is."""
        now = self.clock()
        if now < self._quiet_until:  # «be quiet» (0.3.0): the news goes to the brain, unsaid
            with self._news_lock:
                held = list(self._news)
                self._news.clear()
            for at, text, _ in held:
                self.brain.note(at, text)
            return
        with self._news_lock:
            while self._news:
                at, text, about = self._news[0]
                if now - at <= NEWS_MAX_AGE_S and (about is None or still_true(about, self.sessions)):
                    break
                self._news.popleft()
                if about is not None:
                    log.info("not said, no longer true: %s", text)
            if not self._news:
                return
            _, text, _ = self._news.popleft()
        self.brain.note(now, text)
        if self.say(text):  # heard to the end: the line stays open a moment for your answer
            self.conversation(called=False, wait_s=NEWS_LINE_S, ack=False)
        else:  # you talked over it: you are speaking to walkie
            self.conversation(called=True, ack=False)


def still_true(about: About, sessions: list[Session]) -> bool:
    """Whether news is still true as walkie gets to say it: a permission still asked (and not another one since), a
    question still unanswered, a session done that took no new work since. A session walkie no longer sees can't be
    checked: its news is said."""
    kind, session_id, action = about
    session = next((s for s in sessions if s.id == session_id), None)
    if session is None:
        return True
    if kind == "asking":
        return bool(session.asking) and action.startswith(session.asking)
    if kind == "waiting":
        return session.state == "waiting"
    return session.state != "working"


def _after(text: str, count: int | None) -> str:
    """What follows the first ``count`` characters of ``text`` — from the start of a word they end inside; "" when
    ``count`` is not known."""
    if count is None:
        return ""
    at = min(count, len(text))
    if 0 < at < len(text) and not text[at - 1].isspace() and not text[at].isspace():
        at = text.rfind(" ", 0, at) + 1
    return text[at:].strip()


def pieces(text: str, size: int = PIECE_CHARS) -> list[str]:
    """``text`` in pieces of about ``size`` characters, each ending at a sentence's end; a sentence longer than that
    is cut at a space."""
    out, piece = [], ""
    for sentence in re.split(r"(?<=[.!?])\s+", " ".join(text.split())):
        while len(sentence) > size:
            cut = sentence.rfind(" ", 0, size)
            cut = cut if cut > 0 else size
            if piece:
                out.append(piece)
                piece = ""
            out.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if piece and len(piece) + 1 + len(sentence) > size:
            out.append(piece)
            piece = sentence
        else:
            piece = f"{piece} {sentence}".strip()
    return out + ([piece] if piece else [])


def after_name(words: str, name: str) -> str:
    """What follows the last call of walkie's name in a phrase («…release, Jarvis, are you there?» → «are you there?»);
    "" when the name is not in it. Only a short command of walkie's own is taken from it (radio._local)."""
    found = list(re.finditer(rf"\b{re.escape(name)}\b", words, re.I))
    return words[found[-1].end():].strip() if found else ""


def without_name(words: str, name: str) -> str:
    """Your words without the call itself: «Hey, Jarvis. Tell the backend…» → «Tell the backend…»."""
    call = re.compile(rf"^\W*(?:(?:hey|hi|hello|ok|okay|yo|эй|хей|слушай)\W+)?{re.escape(name)}\W*", re.I)
    rest, removed = call.subn("", words, count=1)
    rest = rest.strip()
    if not removed or not rest:  # no call in it, or nothing but the call: the words stay as they were
        return words.strip()
    return rest[:1].upper() + rest[1:]


def news_of(event: Event) -> str:
    """What to say when a session changed: «Backend is done: All tests pass.» / «Docs is waiting for you: Push?»"""
    title = event.session.title or ("Codex" if event.session.kind == "codex" else "A session")
    text = " ".join(SPOKEN_PATH.sub("", event.session.last_text).split())
    if event.kind == "waiting":
        asked = [s.strip() for s in SENTENCE.findall(text) if s.strip().rstrip("*_)]\"'»”").endswith("?")]
        question = asked[-1] if asked else ""
        return f"{title} is waiting for you" + (f": {question[:160]}" if question else ".")
    first = next((s.strip() for s in SENTENCE.findall(text) if s.strip()), "")
    return f"{title} is done" + (f": {first[:140]}" if first else ".")
