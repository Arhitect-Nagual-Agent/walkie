import threading
import time
from pathlib import Path

import numpy as np
import pytest

import walkie.radio as radio_module
from walkie.brain import Action, Decision
from walkie.radio import NO_BRAIN, NO_LIMIT, Radio, news_of, without_name
from walkie.sessions import Event, Session
from walkie.speech import Speech
from walkie.tts import StreamFailed

WAKE = 7777  # a frame whose first sample is this is «Hey Jarvis»


def silence() -> np.ndarray:
    return np.zeros(1280, dtype=np.int16)


def voice() -> np.ndarray:
    return (3000 * np.sin(np.linspace(0, 200, 1280))).astype(np.int16)


def wake_frame() -> np.ndarray:
    frame = silence()
    frame[0] = WAKE
    return frame


class FakeMic:
    def __init__(self, *frames):
        self.frames = list(frames)
        self.lock = threading.Lock()
        self.replies = []  # (when, frames): your answers, heard once walkie has said its words

    def feed(self, *frames):
        with self.lock:
            self.frames.extend(frames)

    def reply(self, when, *frames):
        """Your answer to walkie, as in life after its words, not over them: heard from the first time the radio
        clears its mic with ``when()`` true. Queued up front, an answer reached the radio's check for a voice over its
        own while walkie still spoke, whenever its voice's thread was slow to end — and was lost there (CI, ubuntu +
        Python 3.10, 04.12, twice: the dictated text never went)."""
        self.replies.append((when, frames))

    def read(self, timeout=1.0):
        with self.lock:
            if self.frames:
                return self.frames.pop(0)
        time.sleep(0.005)
        return None

    def drain(self):
        with self.lock:
            for reply in [r for r in self.replies if r[0]()]:
                self.replies.remove(reply)
                self.frames.extend(reply[1])

    def start(self):
        pass

    def stop(self):
        pass


class FakeWake:
    def feed(self, frame):
        return 1.0 if frame[0] == WAKE else 0.0

    def reset(self):
        pass


class FakeListener:
    """Gives the next scripted phrase once it has been pushed a few frames. A phrase None is noise (no words ever
    come); a phrase False is a recognition that fails."""

    def __init__(self, phrases, language=""):
        self.phrases, self.pushed, self.failed, self.language = phrases, 0, False, language
        self.silences = []  # the pause that ends each phrase, as the radio asked for it (None: the usual)

    def __call__(self, keyterms, silence_s=None):
        self.pushed, self.failed = 0, False
        self.silences.append(silence_s)
        return self

    def heard(self):
        return bool(self.phrases) and self.phrases[0] is not None

    def open(self, timeout=5.0):
        pass

    def push(self, pcm):
        self.pushed += 1

    def result(self):
        if self.pushed < 2 or not self.phrases or self.phrases[0] is None:
            return None
        phrase = self.phrases.pop(0)
        if phrase is False:
            self.failed = True
            return ""
        return phrase

    def commit(self):
        pass

    def close(self):
        pass


class FakeVoice:
    tags = False

    def __init__(self):
        self.said = []

    def speech(self, text):
        self.said.append(text)
        yield b"\x00\x00" * 160


class FakeSpeaker:
    """Takes the sound in at once, then plays ``slow`` seconds unless cut. ``played_s`` — the sound gone out by
    then; ``during`` — what happens while it plays (you start talking)."""

    def __init__(self, slow=0.0, played_s=None, during=None):
        self.slow, self.cuts, self.chunks, self.played_s = slow, 0, 0, 0.0
        self._played_s, self._during = played_s, during
        self._cut = threading.Event()
        self.player = None  # the thread that plays the last phrase

    def playing(self):
        return self.player is not None and self.player.is_alive()

    def play(self, chunks):
        self.player = threading.current_thread()
        self._cut.clear()
        self.played_s = 0.0
        for _ in chunks:
            self.chunks += 1
        self.played_s = self._played_s if self._played_s is not None else self.chunks * 0.01
        if self._during is not None:
            self._during()
        end = time.monotonic() + self.slow
        while time.monotonic() < end:
            if self._cut.is_set():
                return False
            time.sleep(0.01)
        return True

    def cut(self):
        self.cuts += 1
        self._cut.set()


class FakeStream:
    """The voice's socket for one answer: a chunk of sound for each piece of words fed — or none at all (``fails``),
    or the connection dropping after ``drops_after`` chunks, ElevenLabs having made ``made`` characters in all.
    ``spoken`` — the characters begun by a moment of its sound, ten a second."""

    def __init__(self, fails=False, drops_after=None, made=None):
        self.fed, self.closed, self.broken = [], False, False
        self.fails, self.drops_after, self.made = fails, drops_after, made

    def feed(self, text):
        self.fed.append(text)

    def flush(self):
        pass

    def end(self):
        pass

    def close(self):
        self.closed = True

    def chunks(self, halt=None):
        if self.fails:
            raise StreamFailed("no sound in 6 s of the words")
        for count, _ in enumerate(list(self.fed)):
            if self.drops_after is not None and count >= self.drops_after:
                self.broken = True
                return
            yield b"\x00\x00" * 160

    def spoken(self, played_s):
        if self.made is not None and played_s > 1000:  # all it made before the connection dropped
            return self.made
        return int(played_s * 10)


def written(text, stream=None) -> Speech:
    """The brain's words, written to their end, into the voice's socket ``stream``."""
    speech = Speech(stream=stream)
    speech.add(text)
    speech.end()
    return speech


class FakeBrain:
    def __init__(self, *decisions):
        self.decisions, self.heard, self.remembered, self.views = list(decisions), [], [], []
        self.heard_when_cut = []  # what you heard of its words when your voice cut them; None — not cut
        self.readied = self.closed = 0

    def ready(self):
        self.readied += 1

    def close(self):
        self.closed += 1

    def decide(self, words, view, called=False):
        self.heard.append((words, called))
        self.views.append(view)
        return self.decisions.pop(0) if self.decisions else Decision()

    def remember(self, at, heard, said, cut=None):
        self.remembered.append((heard, said))
        self.heard_when_cut.append(cut)

    def note(self, at, news):
        self.remembered.append(("", news))


class FakeWatchers:
    def __init__(self, sessions=(), events=()):
        self.sessions, self.events = list(sessions), list(events)

    def poll(self, now):
        events, self.events = self.events, []
        return self.sessions, events

    def closed(self, now):
        return []

    def threads(self):
        return []


class FakeLink:
    pace_s = 1.0

    def events(self):
        return []

    def tabs(self):
        return []


class FakeHands:
    def __init__(self):
        self.done = []

    def do(self, action, sessions):
        self.done.append(action)
        return f"Sent to {action.name}."

    def sent_lately(self, action):
        return False


class RememberingHands(FakeHands):
    """Hands that know a text went into a session a moment ago, as the real ones keep it (test_hands)."""

    def __init__(self, sent=()):
        super().__init__()
        self.just_sent = set(sent)

    def sent_lately(self, action):
        return (action.session, action.text) in self.just_sent


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(radio_module, "ACK_S", 0.15)
    monkeypatch.setattr(radio_module, "FIRST_WAIT_S", 0.4)
    monkeypatch.setattr(radio_module, "NEWS_LINE_S", 0.2)
    # FILLER_S stays as it is: at 0.2 s, a runner slow to start the brain's thread put «One sec.» into any test — and
    # while it was said, the mic was read and the next phrase lost; no test here has a slow brain
    monkeypatch.setattr(radio_module, "MAX_PHRASE_S", 0.5)
    monkeypatch.setattr(radio_module, "RESULT_WAIT_S", 0.2)
    monkeypatch.setattr(radio_module, "NO_WORDS_S", 0.3)


def make(mic, phrases, *decisions, sessions=(), events=(), speaker=None, hands=None, **radio):
    parts = dict(mic=mic, speaker=speaker or FakeSpeaker(), wake=FakeWake(), listener=FakeListener(list(phrases)),
                 voice=FakeVoice(), brain=FakeBrain(*decisions), watchers=FakeWatchers(sessions, events),
                 link=FakeLink(), hands=hands or FakeHands())
    return Radio(**parts, open_line_s=0.3, **radio), parts


def after_saying(parts, phrase, times=1):
    """For ``FakeMic.reply``: walkie has said ``phrase`` (``times`` times), and its voice is done."""
    return lambda: parts["voice"].said.count(phrase) >= times and not parts["speaker"].playing()


# --- a text that went a moment ago is not sent or asked about again (the radio walkie grew from, 30.11) ----------------
# a cut «to the backend» made the model send the same text once more, and walkie asked whether to send it

JUST_SENT = {("b1", "run the tests")}


def test_a_text_sent_a_moment_ago_is_not_asked_about_again():
    again = Decision(say="Send that to Backend?", confirm=Action("send", "b1", "Backend", "run the tests"))
    radio, parts = make(FakeMic(wake_frame(), voice(), voice(), silence()), ["to the backend"], again,
                        hands=RememberingHands(JUST_SENT))
    radio.step()
    assert parts["voice"].said == ["Already sent that to Backend."]
    assert radio._pending is None  # a «yes» now sends nothing


def test_a_text_sent_a_moment_ago_is_not_sent_twice():
    twice = Decision(actions=[Action("send", "b1", "Backend", "run the tests")])
    radio, parts = make(FakeMic(wake_frame(), voice(), voice(), silence()), ["tell the backend: run the tests"], twice,
                        hands=RememberingHands(JUST_SENT))
    radio.step()
    assert parts["hands"].done == [] and parts["voice"].said == ["Already sent that to Backend."]


def test_asked_again_the_same_text_goes_again():
    twice = Decision(actions=[Action("send", "b1", "Backend", "run the tests")])
    radio, parts = make(FakeMic(wake_frame(), voice(), voice(), silence()), ["tell the backend again: run the tests"],
                        twice, hands=RememberingHands(JUST_SENT))
    radio.step()
    assert [a.text for a in parts["hands"].done] == ["run the tests"]


def test_wake_word_then_a_question_is_answered_and_the_action_done():
    mic = FakeMic(wake_frame(), voice(), voice(), silence())
    decision = Decision(say="Backend is at it.", actions=[Action("send", "b1", "Backend", "add tests")])
    radio, parts = make(mic, ["tell the backend to add tests"], decision)
    radio.step()
    assert parts["brain"].heard == [("tell the backend to add tests", True)]
    assert parts["voice"].said == ["Backend is at it. Sent to Backend."]
    assert [a.text for a in parts["hands"].done] == ["add tests"]


def test_the_brain_is_asked_without_waiting_for_the_recognition_to_close():
    # measured 02.12 (tools/measure_voice.py): closing Scribe's socket took 0.25 s of every phrase, and the radio
    # waited for it before it asked the brain
    class SlowToClose(FakeListener):
        def __init__(self, phrases):
            super().__init__(phrases)
            self.may_close, self.closed = threading.Event(), threading.Event()

        def close(self):
            self.may_close.wait(2)
            self.closed.set()

    radio, parts = make(FakeMic(wake_frame(), voice(), voice(), silence()), [], Decision(say="Backend is at it."))
    radio.listener = slow = SlowToClose(["what's the backend doing?"])
    radio.step()
    assert parts["brain"].heard == [("what's the backend doing?", True)] and not slow.closed.is_set()
    slow.may_close.set()
    assert slow.closed.wait(2)  # and the socket is closed all the same


def test_a_pause_after_the_wake_word_gets_yes():
    mic = FakeMic(wake_frame(), *[silence()] * 3)
    radio, parts = make(mic, ["how's it going"], Decision(say="All quiet."))
    timer = threading.Timer(0.35, lambda: mic.feed(voice(), voice(), voice()))
    timer.start()
    radio.step()
    timer.join()
    assert parts["voice"].said[0] == "Yes?" and "All quiet." in parts["voice"].said


def test_yes_to_send_that_is_done_without_the_model():
    pending = Action("send", "b1", "Backend", "does it have tests")
    mic = FakeMic(wake_frame(), voice(), voice())
    radio, parts = make(mic, ["does the backend have tests", "yes"],
                        Decision(say="Send that to Backend?", confirm=pending))
    mic.reply(after_saying(parts, "Send that to Backend?"), silence(), voice(), voice())
    radio.step()
    assert len(parts["brain"].heard) == 1  # the «yes» never reached the model
    assert parts["hands"].done == [pending]
    assert parts["voice"].said == ["Send that to Backend?", "Sent to Backend."]


def test_a_dictated_text_goes_to_the_session_verbatim():
    waiting = Action("send", "d1", "Docs")
    mic = FakeMic(wake_frame(), voice(), voice())
    radio, parts = make(mic, ["send something to docs", "push it to main, ты понял"],
                        Decision(say="What should I tell Docs?", dictate=waiting))
    mic.reply(after_saying(parts, "What should I tell Docs?"), silence(), voice(), voice())
    radio.step()
    assert [a.text for a in parts["hands"].done] == ["push it to main, ты понял"]


def test_news_is_said_while_idle_and_remembered():
    backend = Session(id="b1", title="Backend", last_text="All 42 tests pass. Coverage is 91%.")
    mic = FakeMic(silence(), silence())
    radio, parts = make(mic, [], events=[Event("done", backend, 400)])
    radio.poll()
    radio.step()
    assert parts["voice"].said == ["Backend is done: All 42 tests pass."]
    assert parts["brain"].remembered == [("", "Backend is done: All 42 tests pass.")]


def test_a_brain_that_does_not_answer_is_said_so():
    mic = FakeMic(wake_frame(), voice(), voice(), silence())
    radio, parts = make(mic, ["hi"], Decision(ok=False))
    radio.step()
    assert parts["voice"].said == [NO_BRAIN]


def test_the_subscriptions_limit_is_said_as_what_it_is():
    # «not answering» would send you looking for a broken network
    mic = FakeMic(wake_frame(), voice(), voice(), silence())
    radio, parts = make(mic, ["hi"], Decision(ok=False, limited=True))
    radio.step()
    assert parts["voice"].said == [NO_LIMIT]


# --- the brain's words, said as it writes them: its socket's sound, cut by your voice ---

def answered(speech, *actions, speaker=None, hands=None, mic=None):
    """A radio asked «how's the backend?», its brain answering in these words as they are written."""
    mic = mic or FakeMic(wake_frame(), voice(), voice(), silence())
    return make(mic, ["how's the backend?"], Decision(stream=speech, actions=list(actions)), speaker=speaker,
                hands=hands)


def test_the_brains_words_play_from_its_socket_and_are_remembered():
    radio, parts = answered(written("The backend is idle.", FakeStream()))
    radio.step()
    assert parts["voice"].said == [] and parts["speaker"].chunks > 0  # the socket's sound; nothing made over HTTP
    assert parts["brain"].remembered == [("how's the backend?", "The backend is idle.")]
    assert parts["brain"].heard_when_cut == [None]  # heard to its end


def test_words_with_no_socket_or_a_socket_that_gives_no_sound_are_said_the_plain_way():
    for socket in (None, FakeStream(fails=True)):
        radio, parts = answered(written("The backend is idle.", socket))
        radio.step()
        assert parts["voice"].said == ["The backend is idle."]
        assert parts["brain"].remembered == [("how's the backend?", "The backend is idle.")]


def test_a_socket_that_drops_in_the_middle_has_the_rest_said_the_plain_way():
    # ElevenLabs had made «The backend i» when the connection dropped: the rest goes from the word it broke off in
    socket = FakeStream(drops_after=1, made=13)
    radio, parts = answered(written("The backend is idle. Docs wait for you.", socket))
    radio.step()
    assert parts["voice"].said == ["is idle. Docs wait for you."]
    assert parts["brain"].remembered == [("how's the backend?", "The backend is idle. Docs wait for you.")]


def test_your_voice_over_the_answer_stops_it_and_what_you_heard_is_remembered():
    mic, socket = FakeMic(wake_frame(), voice(), voice(), silence()), FakeStream()
    talking = FakeSpeaker(slow=2.0, played_s=1.3, during=lambda: mic.feed(*[voice()] * 6))  # «The backend is» begun
    radio, parts = answered(written("The backend is idle. Docs wait for you.", socket), speaker=talking, mic=mic)
    started = time.monotonic()
    radio.step()
    assert talking.cuts == 1 and socket.closed and time.monotonic() - started < 2.0
    assert parts["brain"].remembered[0] == ("how's the backend?", "The backend is")
    assert parts["brain"].heard_when_cut == ["The backend is"]  # the brain is told you cut it there


def test_cut_before_any_of_its_sound_went_out_nothing_of_it_was_heard():
    mic = FakeMic(wake_frame(), voice(), voice(), silence())
    talking = FakeSpeaker(slow=2.0, played_s=0.0, during=lambda: mic.feed(*[voice()] * 6))
    radio, parts = answered(written("The backend is idle.", FakeStream()), speaker=talking, mic=mic)
    radio.step()
    assert parts["brain"].remembered[0] == ("how's the backend?", "")
    assert parts["brain"].heard_when_cut == [""]  # …and that you heard none of it (the review of 02.12)


def test_words_that_broke_off_are_followed_by_saying_the_brain_is_not_answering():
    # the review of 02.12: its Claude Code ended after «The backend works,» — the words stopped, and nothing said why
    speech = Speech(stream=FakeStream())
    speech.add("The backend works, ")
    speech.end(failed=True)
    radio, parts = answered(speech)
    radio.step()
    assert parts["voice"].said == [NO_BRAIN]
    assert parts["brain"].remembered == [("how's the backend?", f"The backend works, {NO_BRAIN}")]


def test_the_tab_it_read_is_shown_before_its_words():
    hands, shown_by_then = FakeHands(), []
    speaker = FakeSpeaker(during=lambda: shown_by_then.append([a.kind for a in hands.done]))
    radio, parts = answered(written("It wants to push.", FakeStream()), Action("show", "d1", "Docs", "claude"),
                            speaker=speaker, hands=hands)
    radio.step()
    assert shown_by_then[0] == ["show"]


def test_the_brain_starts_on_the_wake_word_and_is_let_go_when_walkie_stops():
    radio, parts = make(FakeMic(wake_frame(), voice(), voice(), silence()), ["hi"], Decision(say="Hi."))
    radio.step()
    assert parts["brain"].readied == 1  # its start-up is over by the time you stop talking
    radio.stop()
    radio.run()
    assert parts["brain"].closed == 1


def test_news_heard_to_its_end_does_not_start_the_brain():
    backend = Session(id="b1", title="Backend", last_text="All 42 tests pass.")
    radio, parts = make(FakeMic(silence(), silence()), [], events=[Event("done", backend, 400)])
    radio.poll()
    radio.step()
    assert parts["voice"].said == ["Backend is done: All 42 tests pass."] and parts["brain"].readied == 0


def test_talking_over_walkie_cuts_it_short():
    speaker = FakeSpeaker(slow=2.0)
    mic = FakeMic()
    radio, parts = make(mic, [], speaker=speaker)
    threading.Timer(0.1, lambda: mic.feed(*[voice()] * 6)).start()
    started = time.monotonic()
    assert radio.say("A long story about the backend.") is False
    assert speaker.cuts == 1 and time.monotonic() - started < 1.5


def test_two_replies_not_for_walkie_close_the_line():
    mic = FakeMic(wake_frame(), voice(), voice(), silence(), voice(), voice(), silence(), voice(), voice())
    radio, parts = make(mic, ["(to someone else) pass the salt", "and the pepper", "third"], Decision(), Decision(),
                        Decision(say="should not be reached"))
    radio.step()
    assert len(parts["brain"].heard) == 2 and parts["voice"].said == []


def test_news_formats():
    asks = Session(id="d", title="Docs", last_text="Written all pages. Push them to main?")
    assert news_of(Event("waiting", asks, 30)) == "Docs is waiting for you: Push them to main?"
    plain = Session(id="c", kind="codex", title="", last_text="")
    assert news_of(Event("done", plain, 300)) == "Codex is done."


def test_a_question_with_a_path_in_it_is_said_whole_and_without_the_path():
    # the video's VS Code run, 28.11: «docs is waiting for you: git)?» — the question was cut at the dot in «docs.git»
    asks = Session(id="d", title="docs", last_text="The docs are committed as 1a2a074 in api.md.\n\n"
                   "**Should I push `main` to `origin` (`C:\\walkie-demo\\remotes\\docs.git`)?**")
    assert news_of(Event("waiting", asks, 30)) == "docs is waiting for you: **Should I push `main` to `origin`?**"
    done = Session(id="a", title="api", last_text="Pagination is in app.py now. All 11 tests pass.")
    assert news_of(Event("done", done, 300)) == "api is done: Pagination is in app.py now."


def test_the_call_itself_is_not_part_of_your_words():
    assert without_name("Hey, Jarvis. Tell the backend to run the tests.", "Jarvis") == "Tell the backend to run the tests."
    assert without_name("jarvis how's it going", "Jarvis") == "How's it going"
    assert without_name("Jarvis", "Jarvis") == "Jarvis"  # only the name: kept, the brain sees the call
    assert without_name("Ask Jarvis later", "Jarvis") == "Ask Jarvis later"


class FakeSenior:
    def __init__(self):
        self.asked, self.words, self.folders = [], [], []

    def ask(self, question, context, folders, done, words=""):
        self.asked.append(question)
        self.words.append(words)
        self.folders.append(list(folders))
        return ""


def test_an_unanswered_send_that_dies_with_its_conversation():
    pending = Action("send", "d1", "Docs", "does it have tests")
    mic = FakeMic(wake_frame(), voice(), voice())
    radio, parts = make(mic, ["does docs have tests", "Hey Jarvis, how is the backend doing?"],
                        Decision(say="Send that to Docs?", confirm=pending), Decision(say="Busy."))
    radio.step()  # the line closes without an answer
    mic.feed(wake_frame(), voice(), voice())
    radio.step()
    assert parts["hands"].done == [] and [w for w, _ in parts["brain"].heard][-1] == "How is the backend doing?"


def test_a_dictation_that_dies_with_its_conversation():
    mic = FakeMic(wake_frame(), voice(), voice())
    radio, parts = make(mic, ["send something to docs", "how is the backend doing"],
                        Decision(say="What should I tell Docs?", dictate=Action("send", "d1", "Docs")),
                        Decision(say="Busy."))
    radio.step()
    mic.feed(wake_frame(), voice(), voice())
    radio.step()
    assert parts["hands"].done == []


@pytest.mark.parametrize("answer,sent", [
    ("yes", True), ("yes please", True), ("да", True), ("давай, отправляй", True), ("sure, go ahead", True),
    ("okay never mind", False), ("да нет, не надо", False), ("ok, no", False), ("sure, cancel that", False),
    ("yes and tell docs too", False),
])
def test_yes_must_be_the_whole_answer(answer, sent):
    pending = Action("send", "b1", "Backend", "add tests")
    mic = FakeMic(wake_frame(), voice(), voice())
    radio, parts = make(mic, ["add tests to backend maybe", answer],
                        Decision(say="Send that to Backend?", confirm=pending), Decision(say="Okay."))
    mic.reply(after_saying(parts, "Send that to Backend?"), silence(), voice(), voice())
    radio.step()
    assert len(parts["brain"].heard) == (1 if sent else 2)  # your answer was heard, whatever it said
    assert (parts["hands"].done == [pending]) is sent


def test_noise_without_words_closes_the_line_quietly():
    mic = FakeMic(wake_frame(), voice(), voice())
    radio, parts = make(mic, ["how's it going", None], Decision(say="All quiet."))
    mic.reply(after_saying(parts, "All quiet."), silence(), voice(), voice())
    started = time.monotonic()
    radio.step()
    assert parts["voice"].said == ["All quiet."] and time.monotonic() - started < 3
    assert not mic.frames and not mic.replies  # the noise was heard — and let go


def test_two_failed_recognitions_end_the_talk():
    mic = FakeMic(wake_frame(), voice(), voice())
    radio, parts = make(mic, [False, False, "never reached"], Decision(say="should not be reached"))
    mic.reply(after_saying(parts, radio_module.DEAF), silence(), voice(), voice())
    mic.reply(after_saying(parts, radio_module.DEAF, times=2), silence(), voice(), voice())
    radio.step()
    assert parts["voice"].said == [radio_module.DEAF, radio_module.DEAF] and parts["brain"].heard == []


def test_news_is_said_one_by_one_and_none_is_lost():
    sessions = [Session(id=f"s{i}", title=f"Job {i}", last_text=f"Job {i} finished.") for i in range(4)]
    mic = FakeMic(*[silence()] * 8)
    radio, parts = make(mic, [], events=[Event("done", s, 400) for s in sessions])
    radio.poll()
    for _ in range(4):
        radio.step()
    assert parts["voice"].said == [f"Job {i} is done: Job {i} finished." for i in range(4)]


def test_a_dropped_task_is_told():
    class Dropping(FakeLink):
        def events(self):
            return [{"kind": "dropped", "session": "b1", "reason": "the turn was cancelled"}]

    mic = FakeMic(silence(), silence())
    radio, parts = make(mic, [], sessions=[Session(id="b1", title="Backend")])
    radio.link = Dropping()
    radio.poll()
    radio.step()
    assert parts["voice"].said == ["Backend didn't take your task: the turn was cancelled."]


def test_a_permission_is_told_in_words_and_a_question_once():
    # found by the video's live run, 28.11: a session asking with AskUserQuestion was told twice — «docs is waiting
    # for you» (its transcript) and «docs needs your permission for AskUserQuestion» (the plugin); and on Windows the
    # shell tool is «PowerShell», which means nothing said aloud
    class Asking(FakeLink):
        def events(self):
            return [{"kind": "waiting", "session": "d1", "action": "AskUserQuestion"},
                    {"kind": "waiting", "session": "w1", "action": "PowerShell node --test"},
                    {"kind": "waiting", "session": "a1", "action": "Bash python -m unittest"},
                    {"kind": "waiting", "session": "b1", "action": "Edit C:/work/app.py"},
                    {"kind": "waiting", "session": "f1", "action": "WebFetch https://example.com"}]

    mic = FakeMic(*[silence() for _ in range(6)])
    sessions = [Session(id="d1", title="docs", state="waiting"),
                Session(id="w1", title="web", state="waiting", asking="PowerShell node --test"),
                Session(id="a1", title="api", state="waiting", asking="Bash python -m unittest"),
                Session(id="b1", title="Backend", state="waiting", asking="Edit C:/work/app.py"),
                Session(id="f1", title="Fetcher", state="waiting", asking="WebFetch https://example.com")]
    radio, parts = make(mic, [], sessions=sessions)
    radio.link = Asking()
    radio.poll()
    for _ in range(5):
        radio.step()
    assert parts["voice"].said == ["web needs your permission to run a command.",
                                   "api needs your permission to run a command.",
                                   "Backend needs your permission to edit a file.",
                                   "Fetcher needs your permission for WebFetch."]


class Told(FakeLink):
    """A link whose plugins told these events once."""

    def __init__(self, *told):
        self.told = list(told)

    def events(self):
        taken, self.told = self.told, []
        return taken


def test_news_no_longer_true_by_the_time_walkie_speaks_is_not_said():
    # found by the video's VS Code run, 28.11: a permission asked while you talked to walkie waited its turn and was
    # told 16 s after you had stopped that session: «… needs your permission to run a command», no dialog open
    notes = Session(id="n1", title="notes", state="waiting", asking="Bash node --test")
    docs = Session(id="d1", title="docs", state="waiting", last_text="Pushed. Should I tag it?")
    api = Session(id="a1", title="api", state="idle", last_text="All 12 tests pass.")
    mic = FakeMic(*[silence() for _ in range(6)])
    radio, parts = make(mic, [], sessions=[notes, docs, api],
                        events=[Event("waiting", docs, 30), Event("done", api, 400)])
    radio.link = Told({"kind": "waiting", "session": "n1", "action": "Bash node --test"})
    radio.poll()
    # before walkie had a quiet moment: notes was stopped, docs answered at the keyboard, api given new work
    parts["watchers"].sessions = [Session(id="n1", title="notes", state="idle"),
                                  Session(id="d1", title="docs", state="working"),
                                  Session(id="a1", title="api", state="working")]
    radio.poll()
    for _ in range(3):
        radio.step()
    assert parts["voice"].said == [] and parts["brain"].remembered == []


def test_of_two_permissions_asked_one_after_the_other_only_the_one_still_asked_is_said():
    backend = Session(id="b1", title="Backend", state="waiting", asking="WebFetch https://example.com")
    mic = FakeMic(*[silence() for _ in range(4)])
    radio, parts = make(mic, [], sessions=[backend])
    radio.link = Told({"kind": "waiting", "session": "b1", "action": "Edit C:/work/app.py"},
                      {"kind": "waiting", "session": "b1", "action": "WebFetch https://example.com"})
    radio.poll()
    for _ in range(2):
        radio.step()
    assert parts["voice"].said == ["Backend needs your permission for WebFetch."]


def test_a_permission_told_while_the_sessions_were_read_is_still_said():
    # the plugin's word and the sessions' asks are read in one poll: the word first, so the sessions read after it
    # already show the ask — read the other way round, a true permission could be checked against older sessions
    class Racing(Told):
        def events(self):
            taken = super().events()
            parts["watchers"].sessions = [Session(id="w1", title="web", state="waiting", asking="Bash node --test")]
            return taken

    mic = FakeMic(*[silence() for _ in range(2)])
    radio, parts = make(mic, [], sessions=[Session(id="w1", title="web", state="working")])
    radio.link = Racing({"kind": "waiting", "session": "w1", "action": "Bash node --test"})
    radio.poll()
    radio.step()
    assert parts["voice"].said == ["web needs your permission to run a command."]


def test_a_confirmed_question_goes_to_the_senior():
    pending = Action("senior", text="compare the sessions")
    mic = FakeMic(wake_frame(), voice(), voice())
    radio, parts = make(mic, ["compare what the sessions did", "yes"],
                        Decision(say="Ask the senior?", confirm=pending))
    mic.reply(after_saying(parts, "Ask the senior?"), silence(), voice(), voice())
    radio.senior = FakeSenior()
    radio.step()
    assert radio.senior.asked == ["compare the sessions"]
    assert radio.senior.words == ["compare what the sessions did"]  # what you asked, not your «yes»


def test_the_senior_gets_your_own_words_with_the_brains_question():
    mic = FakeMic(wake_frame(), voice(), voice())
    radio, parts = make(mic, ["Look at what backend did last, ask the senior"],
                        Decision(actions=[Action("senior", text="Explore the backend session's last change")]))
    radio.senior = FakeSenior()
    radio.step()
    assert radio.senior.asked == ["Explore the backend session's last change"]
    assert radio.senior.words == ["Look at what backend did last, ask the senior"]


# --- 0.3.0, batch 3 — the radio's short phrases, done at once without the model (a phrase whole, five words at most) --

def test_are_you_there_is_answered_at_once_without_the_model():
    radio, parts = make(FakeMic(wake_frame(), voice(), voice()), ["Jarvis, are you there?"])
    radio.step()
    assert parts["voice"].said == ["I'm here."] and parts["brain"].heard == []


def test_repeat_says_the_last_thing_again():
    mic = FakeMic(wake_frame(), voice(), voice())
    radio, parts = make(mic, ["how's it going", "повтори"], Decision(say="All quiet."))
    mic.reply(after_saying(parts, "All quiet."), silence(), voice(), voice())
    radio.step()
    assert parts["voice"].said == ["All quiet.", "All quiet."] and len(parts["brain"].heard) == 1


def test_thanks_ends_the_talk():
    mic = FakeMic(wake_frame(), voice(), voice())
    radio, parts = make(mic, ["how's it going", "thanks", "never heard"], Decision(say="All quiet."))
    mic.reply(after_saying(parts, "All quiet."), silence(), voice(), voice())
    mic.reply(after_saying(parts, "Over."), silence(), voice(), voice())
    radio.step()
    assert parts["voice"].said == ["All quiet.", "Over."] and len(parts["brain"].heard) == 1


def test_a_longer_phrase_with_those_words_goes_to_the_model():
    radio, parts = make(FakeMic(wake_frame(), voice(), voice()), ["are you there with the backend logs"],
                        Decision(say="Backend wrote no logs."))
    radio.step()
    assert parts["voice"].said == ["Backend wrote no logs."] and len(parts["brain"].heard) == 1


def test_be_quiet_holds_walkies_own_news_for_an_hour_and_speak_again_lifts_it():
    now = [1_800_000_000.0]
    backend = Session(id="b1", title="Backend", last_text="All 42 tests pass.")
    mic = FakeMic(wake_frame(), voice(), voice())
    radio, parts = make(mic, ["be quiet", "можешь говорить"], clock=lambda: now[0])
    radio.step()
    assert parts["voice"].said == ["Okay, I'll keep quiet for an hour."]
    parts["watchers"].events = [Event("done", backend, 400)]
    radio.poll()
    mic.feed(silence())
    radio.step()
    assert parts["voice"].said == ["Okay, I'll keep quiet for an hour."]  # held — and the brain knows it
    assert ("", "Backend is done: All 42 tests pass.") in parts["brain"].remembered
    mic.feed(wake_frame(), voice(), voice())
    radio.step()  # «можешь говорить»
    assert parts["voice"].said[-1] == "Okay, I'm talking again."
    parts["watchers"].events = [Event("done", backend, 400)]
    radio.poll()
    mic.feed(silence())
    radio.step()
    assert parts["voice"].said[-1] == "Backend is done: All 42 tests pass."


def test_go_on_says_the_rest_of_an_answer_you_cut():
    mic, socket = FakeMic(wake_frame(), voice(), voice(), silence()), FakeStream()
    talking = FakeSpeaker(slow=2.0, played_s=1.3, during=lambda: mic.feed(*[voice()] * 6))  # «The backend is» begun
    radio, parts = answered(written("The backend is idle. Docs wait for you.", socket), speaker=talking, mic=mic)
    radio.listener = FakeListener(["how's the backend?", "продолжай"])
    radio.step()
    assert parts["voice"].said == ["The backend is idle. Docs wait for you."]  # from the sentence it was cut in
    assert len(parts["brain"].heard) == 1


def test_be_quiet_closes_the_line():
    mic = FakeMic(wake_frame(), voice(), voice())
    radio, parts = make(mic, ["be quiet", "tell docs to push"], Decision(say="should not be reached"))
    mic.reply(after_saying(parts, "Okay, I'll keep quiet for an hour."), silence(), voice(), voice())
    radio.step()
    assert parts["brain"].heard == []  # the next words, without the wake word, are not for walkie


@pytest.mark.parametrize("words,said", [
    ("Всё, спасибо!", "Over."), ("тихо", "Okay, I'll keep quiet for an hour."), ("Ты тут?", "I'm here."),
    ("can you hear me", "I'm here."), ("say that again", "I haven't said anything yet."),
    ("Повтори ещё раз", "I haven't said anything yet."), ("you can talk again", "Okay, I'm talking again."),
    ("That’s all, thanks", "Over."), ("go on", "There's nothing left of it.")])
def test_the_short_phrases_in_both_languages(words, said):
    radio, _ = make(FakeMic(), [])
    assert radio._local(words)[0] == said


# --- 0.3.0, batch 3b — «stop / not that» right after a send stops the turn that text started (the radio's) ---

def test_stop_right_after_a_send_stops_the_turn_that_text_started():
    mic = FakeMic(wake_frame(), voice(), voice())
    radio, parts = make(mic, ["tell docs to push", "стой"], Decision(actions=[Action("send", "d1", "Docs", "push")]))
    mic.reply(after_saying(parts, "Sent to Docs."), silence(), voice(), voice())
    radio.step()
    assert [(a.kind, a.session) for a in parts["hands"].done] == [("send", "d1"), ("stop", "d1")]
    assert len(parts["brain"].heard) == 1  # the model was not asked which session


def test_stop_long_after_a_send_or_with_nothing_sent_goes_to_the_model():
    now = [1_800_000_000.0]
    radio, parts = make(FakeMic(), [], clock=lambda: now[0])
    assert radio._local("stop") is None  # nothing sent
    radio._sent_to = ("d1", "Docs", now[0] - 61)
    assert radio._local("not that") is None and parts["hands"].done == []  # a minute later it is no undo
    radio._sent_to = ("d1", "Docs", now[0] - 5)
    radio._local("Не то!")
    assert [(a.kind, a.session) for a in parts["hands"].done] == [("stop", "d1")]


def test_a_send_that_did_not_go_is_no_undo_and_a_second_stop_is_none():
    now = [1_800_000_000.0]
    radio, parts = make(FakeMic(), [], clock=lambda: now[0])
    radio._sent(Action("send", "d1", "Docs", "push"), "Docs isn't on the link — is the walkie-link plugin installed?")
    assert radio._sent_to is None  # nothing went in: nothing to stop
    radio._sent(Action("send", "d1", "Docs", "push"), "Sent to Docs.")
    radio._local("стой")
    assert radio._local("стой") is None and len(parts["hands"].done) == 1  # one undo per send


def test_stop_right_after_a_dictated_text_stops_that_session():
    waiting = Action("send", "d1", "Docs")
    mic = FakeMic(wake_frame(), voice(), voice())
    radio, parts = make(mic, ["send something to docs", "push it to main", "not that"],
                        Decision(say="What should I tell Docs?", dictate=waiting))
    mic.reply(after_saying(parts, "What should I tell Docs?"), silence(), voice(), voice())
    mic.reply(after_saying(parts, "Sent to Docs."), silence(), voice(), voice())
    radio.step()
    assert [(a.kind, a.session) for a in parts["hands"].done] == [("send", "d1"), ("stop", "d1")]


# --- 0.3.0, batch 3b — «try again» within two minutes of a refusal for a passing reason repeats what was refused ---

class FlakyHands(FakeHands):
    """Hands that refuse the first action with ``first`` and do the rest."""

    def __init__(self, first):
        super().__init__()
        self.first = first

    def do(self, action, sessions):
        self.done.append(action)
        said, self.first = (self.first, None) if self.first else (f"Sent to {action.name}.", None)
        return said


def test_try_again_repeats_an_action_refused_for_a_passing_reason():
    typing = "Codex: you're typing — I didn't take the keyboard."
    mic = FakeMic(wake_frame(), voice(), voice())
    radio, parts = make(mic, ["tell codex to bump the image", "попробуй ещё раз"],
                        Decision(actions=[Action("send", "x1", "Codex", "bump the image")]), hands=FlakyHands(typing))
    mic.reply(after_saying(parts, typing), silence(), voice(), voice())
    radio.step()
    assert [(a.kind, a.text) for a in parts["hands"].done] == [("send", "bump the image")] * 2
    assert parts["voice"].said[-1] == "Sent to Codex." and len(parts["brain"].heard) == 1


def test_try_again_is_no_retry_of_what_failed_for_good_or_long_ago():
    now = [1_800_000_000.0]
    radio, parts = make(FakeMic(), [], clock=lambda: now[0])
    assert radio._local("try again") is None  # nothing refused
    send = Action("send", "d1", "Docs", "push")
    radio._refusal(send, "tell docs to push", "Docs isn't on the link — is the walkie-link plugin installed?")
    assert radio._local("try again") is None  # not a passing reason
    radio._refusal(send, "tell docs to push", "VS Code: VS Code took it and said nothing.")
    assert radio._local("try again") is None  # it may have gone through: never twice
    radio._refusal(send, "tell docs to push", "VS Code: VS Code did not answer.")
    now[0] += 121
    assert radio._local("try again") is None and parts["hands"].done == []  # two minutes on: too late


def test_try_again_once_per_refusal_and_again_after_a_new_one():
    silent = "VS Code: VS Code did not answer."
    hands = FlakyHands(silent)
    radio, parts = make(FakeMic(), [], hands=hands)
    send = Action("send", "d1", "Docs", "push")
    radio._refusal(send, "tell docs to push", silent)
    assert radio._local("try again") == (silent, False)  # refused again for a passing reason…
    assert radio._local("try again") == ("Sent to Docs.", False)  # …so it may be tried once more
    assert radio._local("try again") is None and len(hands.done) == 2  # done: a third «try again» sends nothing


def test_try_again_repeats_a_dictated_text_that_was_refused():
    typing = "Codex: you're typing — I didn't take the keyboard."
    waiting = Action("send", "x1", "Codex")
    mic = FakeMic(wake_frame(), voice(), voice())
    radio, parts = make(mic, ["send something to codex", "bump the base image", "try again"],
                        Decision(say="What should I tell Codex?", dictate=waiting), hands=FlakyHands(typing))
    mic.reply(after_saying(parts, "What should I tell Codex?"), silence(), voice(), voice())
    mic.reply(after_saying(parts, typing), silence(), voice(), voice())
    radio.step()
    assert [a.text for a in parts["hands"].done] == ["bump the base image"] * 2


# --- 0.3.0, batch 3b — «read it word for word»: a session's last message as it is, in pieces; «next» for more ---

LONG = " ".join(f"Step {n} of the deploy is done and checked against the staging logs." for n in range(1, 31))


def test_read_word_for_word_reads_the_last_message_as_it_is_in_pieces():
    docs = Session(id="d1", title="Docs", last_text=LONG, last_ts=1.0)
    web = Session(id="w1", title="Web", last_text="Nothing here.", last_ts=1.0)
    radio, parts = make(FakeMic(), [], sessions=[docs, web])
    radio.poll()
    first, end = radio._local("прочитай дословно docs")
    assert first.startswith("Step 1 of the deploy") and first.endswith("Say next for more.") and not end
    assert 700 < len(first) <= 950
    second, _ = radio._local("дальше")
    assert second.startswith("Step ") and second != first
    rest = [radio._local("next")[0] for _ in range(3)]  # the third piece, the end, then an ordinary «go on»
    assert rest[1:] == ["That's the end of it.", "There's nothing left of it."] and parts["brain"].heard == []
    assert not rest[0].endswith("Say next for more.")  # the last piece asks for nothing more
    assert "".join(p.replace(" Say next for more.", " ") for p in [first, second, *rest[:-2]]).count("Step") == 30


def test_word_for_word_says_a_path_by_its_file_name_and_asks_which_session():
    docs = Session(id="d1", title="Docs", last_text=r"Changed `C:\walkie-demo\api\app.py` and /work/docs/api.md.")
    web = Session(id="w1", title="Web", last_text="Done.")
    radio, _ = make(FakeMic(), [], sessions=[docs, web])
    radio.poll()
    assert radio._local("read it word for word docs") == ("Changed app.py and api.md.", False)
    assert radio._local("read it word for word")[0].startswith("Which session?")  # two, none named


def test_word_for_word_is_said_whole_not_cut_at_the_answers_limit():
    docs = Session(id="d1", title="Docs", last_text=LONG)
    mic = FakeMic(wake_frame(), voice(), voice())
    radio, parts = make(mic, ["прочитай дословно docs"], sessions=[docs])
    radio.poll()
    radio.step()
    assert len(parts["voice"].said[0]) > 700  # an answer is cut near 400 characters; a piece read out is not


def test_a_sentence_longer_than_a_piece_is_cut_at_a_space():
    from walkie.radio import pieces
    words = " ".join(["word"] * 500)  # 2499 characters, not one sentence's end
    cut = pieces(words)
    assert len(cut) == 3 and all(len(p) <= 900 for p in cut) and " ".join(cut) == words


def test_word_for_word_with_no_name_reads_the_only_one_or_the_one_just_acted_on():
    docs = Session(id="d1", title="Docs", last_text="Docs are pushed.")
    radio, _ = make(FakeMic(), [], sessions=[docs])
    radio.poll()
    assert radio._local("read it word for word") == ("Docs are pushed.", False)  # the only one that said anything
    web = Session(id="w1", title="Web", last_text="The button is blue now.")
    radio, _ = make(FakeMic(), [], sessions=[docs, web])
    radio.poll()
    radio._sent(Action("send", "w1", "Web", "make it blue"), "Sent to Web.")
    assert radio._local("прочитай дословно") == ("The button is blue now.", False)  # the one just acted on


def test_word_for_word_with_a_name_two_sessions_share_asks_which():
    first = Session(id="a1", title="API docs", last_text="Docs written.")
    second = Session(id="a2", title="API tests", last_text="Tests pass.")
    radio, _ = make(FakeMic(), [], sessions=[first, second])
    radio.poll()
    assert radio._local("read it word for word api")[0].startswith("Which session?")  # never the first of two


# --- 0.3.0, batch 3b — a short command after the name at the end of a longer phrase (the radio's) ---

def test_a_short_command_after_the_name_at_the_end_of_a_long_phrase_is_done():
    radio, parts = make(FakeMic(wake_frame(), voice(), voice()),
                        ["I was telling Bob about the release, Jarvis, are you there?"])
    radio.step()
    assert parts["voice"].said == ["I'm here."] and parts["brain"].heard == []


def test_the_name_inside_a_text_is_no_call():
    radio, parts = make(FakeMic(wake_frame(), voice(), voice()), ["tell docs that Jarvis says thanks"],
                        Decision(say="Send that to Docs?"))
    radio.step()
    assert len(parts["brain"].heard) == 1  # «says thanks» after the name is no short command of walkie's


def test_the_command_is_what_follows_the_last_call_of_the_name():
    from walkie.radio import after_name
    assert after_name("Jarvis, I told Bob about Jarvis. Jarvis, are you there?", "Jarvis") == ", are you there?"
    assert after_name("tell docs to push", "Jarvis") == ""


# --- 0.3.0, batch 3b — dictation: «take a note for docs» → «Go ahead.», a long phrase (2.5 s pause, up to 5 min) ---

def test_dictate_to_a_session_takes_a_long_phrase_and_sends_it_whole():
    docs = Session(id="d1", title="Docs", last_text="Ready.")
    mic = FakeMic(wake_frame(), voice(), voice())
    radio, parts = make(mic, ["запоминай текст для docs", "first point. second point. third point.", "thanks"],
                        sessions=[docs])
    radio.poll()
    mic.reply(after_saying(parts, "Go ahead."), silence(), voice(), voice())
    mic.reply(after_saying(parts, "Sent to Docs."), silence(), voice(), voice())
    radio.step()
    assert parts["voice"].said[0] == "Go ahead." and parts["brain"].heard == []
    assert [(a.session, a.text) for a in parts["hands"].done] == [("d1", "first point. second point. third point.")]
    # the dictation has a long pause; the phrase after it the usual one again
    assert parts["listener"].silences == [None, radio_module.DICTATION_SILENCE_S, None]


def test_the_listener_is_made_with_the_pause_asked_for():
    from types import SimpleNamespace

    from walkie.stt import SILENCE_S, make_listener
    config = SimpleNamespace(elevenlabs_key="k", stt_model="scribe_v3_live", language="")
    assert make_listener(config, [], 2.5)._silence == 2.5 and make_listener(config, [])._silence == SILENCE_S


def test_dictate_with_no_session_to_tell_asks_which():
    docs, web = Session(id="d1", title="Docs", last_text="x"), Session(id="w1", title="Web", last_text="y")
    radio, _ = make(FakeMic(), [], sessions=[docs, web])
    radio.poll()
    assert radio._local("take a note")[0].startswith("For which session?") and radio._dictating is None


class Committing(FakeListener):
    """Long speech: no text until the radio closes the phrase (commit); when it did is kept."""

    def __init__(self, phrases):
        super().__init__(phrases)
        self.committed_after = None
        self.opened = 0.0

    def __call__(self, keyterms, silence_s=None):
        self.opened = time.monotonic()
        return super().__call__(keyterms, silence_s)

    def result(self):
        return super().result() if self.committed_after is not None else None

    def commit(self):
        self.committed_after = time.monotonic() - self.opened


def test_a_dictation_is_closed_later_than_a_phrase(monkeypatch):
    monkeypatch.setattr(radio_module, "MAX_DICTATION_S", 1.2)  # MAX_PHRASE_S is 0.5 here (the quick fixture)
    radio, parts = make(FakeMic(voice(), voice()), [])
    radio.listener = slow = Committing(["a long dictation"])
    radio._long_phrase = True
    assert radio.listen(5.0, ack=False) == "a long dictation"
    assert slow.committed_after >= 1.1  # not at a phrase's 0.5 s


# --- 0.3.0, batch 4 — «close file access» by voice, without the model; there is no opening it by voice ---

class FakeLookup:
    def __init__(self):
        self.closed = 0

    def close_files(self):
        self.closed += 1

    def files_open(self):
        return not self.closed


def test_close_file_access_by_voice_without_the_model():
    lookup = FakeLookup()
    radio, parts = make(FakeMic(wake_frame(), voice(), voice()), ["закрой доступ к файлам"], lookup=lookup)
    radio.step()
    assert lookup.closed == 1 and parts["brain"].heard == []
    assert parts["voice"].said == [radio_module.FILES_OFF_SAID]


def test_there_is_no_opening_file_access_by_voice():
    radio, _ = make(FakeMic(), [], lookup=FakeLookup())
    assert radio._local("открой доступ к файлам") is None and radio._local("turn file access on") is None


def test_the_radio_closes_the_brains_own_lookup():
    # one lookup, the brain's: what the voice closes is what the brain reads files through (__main__.build)
    lookup = FakeLookup()
    radio, parts = make(FakeMic(), [])
    parts["brain"].lookup = lookup
    radio = Radio(**parts, open_line_s=0.3)
    radio._local("close file access")
    assert lookup.closed == 1


# --- 0.3.0, batch 4 — «think on Sonnet»: walkie's own brain on another model, without asking the model ---

class Moving(FakeBrain):
    def __init__(self, *decisions):
        super().__init__(*decisions)
        self.used = []

    def use(self, model):
        self.used.append(model)
        return f"Now I think on {model.capitalize()}."


def test_think_on_a_model_moves_the_brain_without_asking_it():
    # a phrase, not a tool of the model's: a brain on a model that does not answer (one your plan lacks) could not
    # be asked to move back
    radio, parts = make(FakeMic(), [])
    parts["brain"] = Moving()
    radio = Radio(**parts, open_line_s=0.3)
    for said, model in (("think on sonnet", "sonnet"), ("Think on Opus, please.", "opus"),
                        ("switch your brain to haiku", "haiku"), ("думай на соннете", "sonnet"),
                        ("переключись на опус", "opus"), ("смени свою модель на хайку", "haiku"),
                        ("think on fable", "fable")):
        assert radio._local(said) == (f"Now I think on {model.capitalize()}.", False), said
    assert parts["brain"].used == ["sonnet", "opus", "haiku", "sonnet", "opus", "haiku", "fable"]
    for other in ("put the backend on sonnet", "i think the backend should be on sonnet", "think about sonnet",
                  "switch to sonnet"):
        assert radio._local(other) is None, other  # a session's model, or no order: the model's to work out


def test_think_on_is_said_and_remembered_and_a_brain_that_cant_move_says_so():
    radio, parts = make(FakeMic(wake_frame(), voice(), voice()), ["думай на соннете"])
    parts["brain"] = Moving()
    radio = Radio(**parts, open_line_s=0.3)
    radio.step()
    assert parts["brain"].used == ["sonnet"] and parts["brain"].heard == []
    assert parts["voice"].said == ["Now I think on Sonnet."]
    assert ("думай на соннете", "Now I think on Sonnet.") in parts["brain"].remembered
    plain, _ = make(FakeMic(), [])  # a brain of your own with no use()
    assert plain._local("think on sonnet") == ("I can't change my own model here.", False)


# --- 0.3.0, batch 5 — the language a phrase was heard in goes to the brain with it ---

def test_the_brain_is_told_the_language_a_phrase_was_heard_in():
    radio, parts = make(FakeMic(wake_frame(), voice(), voice()), [])
    parts["listener"] = FakeListener(["simamisha backend"], language="sw")
    radio = Radio(**parts, open_line_s=0.3)
    radio.step()
    assert parts["brain"].heard[0][0] == "simamisha backend" and parts["brain"].views[0].language == "sw"


@pytest.mark.parametrize("said, answer", [
    ("¿Estás ahí?", "I'm here."), ("silencio", "Okay, I'll keep quiet for an hour."), ("eso es todo", "Over."),
    ("cierra el acceso a los archivos", radio_module.FILES_OFF_SAID), ("repite", "I haven't said anything yet."),
])
def test_spanish_short_phrases_are_done_without_the_model(said, answer):
    radio, _ = make(FakeMic(), [], lookup=FakeLookup())
    assert radio._local(said)[0] == answer, said


def test_spanish_moves_the_brain_too():
    radio, parts = make(FakeMic(), [])
    parts["brain"] = Moving()
    radio = Radio(**parts, open_line_s=0.3)
    assert radio._local("piensa con sonnet") == ("Now I think on Sonnet.", False)


@pytest.mark.parametrize("said, answer", [
    ("bist du da?", "I'm here."), ("tu es là ?", "I'm here."), ("tá aí?", "I'm here."), ("ci sei?", "I'm here."),
    ("ти тут?", "I'm here."), ("jesteś tam?", "I'm here."), ("orada mısın?", "I'm here."),
    ("có nghe không?", "I'm here."), ("kamu dengar?", "I'm here."),
    ("danke", "Over."), ("merci", "Over."), ("obrigado", "Over."), ("grazie", "Over."), ("дякую", "Over."),
    ("dziękuję", "Over."), ("teşekkürler", "Over."), ("cảm ơn", "Over."), ("terima kasih", "Over."),
    ("sei still", "Okay, I'll keep quiet for an hour."), ("im lặng", "Okay, I'll keep quiet for an hour."),
])
def test_every_languages_short_phrases_are_done_without_the_model(said, answer):
    radio, _ = make(FakeMic(), [], lookup=FakeLookup())
    assert radio._local(said)[0] == answer, said


# --- 0.3.0, the radio's senior: what it is busy with reaches the brain; closed file access holds it too ---

def test_the_brain_sees_what_the_senior_is_busy_with():
    class Busy(FakeSenior):
        def status(self):
            return "The senior is thinking about «what's left?» — for 2 minutes now."

    radio, _ = make(FakeMic(), [], senior=Busy())
    assert radio.view().senior == "The senior is thinking about «what's left?» — for 2 minutes now."
    plain, _ = make(FakeMic(), [], senior=FakeSenior())  # a senior of your own with no status: nothing told
    assert plain.view().senior == ""


def test_with_file_access_closed_the_senior_reads_the_sessions_transcripts_only():
    api = Session(id="b1", title="Backend", cwd="/work/api", path="/home/you/.claude/projects/api/b1.jsonl")
    senior, lookup = FakeSenior(), FakeLookup()
    radio, _ = make(FakeMic(), [], sessions=[api], senior=senior, lookup=lookup, senior_dirs=("/work/shared",))
    radio.sessions = [api]
    radio.ask_senior("what's left?")
    assert set(senior.folders[0]) == {Path("/work/api"), Path("/home/you/.claude/projects/api"), Path("/work/shared")}
    lookup.close_files()
    radio.ask_senior("what's left now?")
    assert senior.folders[1] == [Path("/home/you/.claude/projects/api")]  # no project, no folder of yours


def test_the_radio_tells_its_state_for_walkie_status():
    radio, _ = make(FakeMic(), [], lookup=FakeLookup())
    radio.sessions = [Session(id="b1", title="Backend")]
    assert radio.state() == {"sessions": 1, "files": True, "brain": "", "quiet_min": 0}
    radio._local("be quiet")
    radio._local("close file access")
    assert radio.state()["quiet_min"] == 60 and radio.state()["files"] is False


def test_the_brain_sees_what_you_asked_each_session():
    class Remembering(FakeHands):
        class errands:  # noqa: N801 - walkie.errands.Errands as the hands hold it
            @staticmethod
            def recent():
                return {"b1": [(1.0, "pick a laptop")]}

    radio, _ = make(FakeMic(), [], hands=Remembering())
    assert radio.view().errands == {"b1": [(1.0, "pick a laptop")]}
    plain, _ = make(FakeMic(), [])
    assert plain.view().errands == {}


# --- 0.3.0: a finished turn told in a sentence of its own (the radio's retelling, Haiku) ---

class FakeTeller:
    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def ask(self, title, text):
        self.asked.append((title, text))
        return self.answer


def told_news(radio, wait_s=2.0):
    end = time.monotonic() + wait_s
    while not radio._news and time.monotonic() < end:
        time.sleep(0.01)


def test_a_finished_turn_is_told_in_a_sentence_of_the_tellers():
    backend = Session(id="b1", title="Backend", last_text="I've completed the task. Here is what changed: …")
    teller = FakeTeller("All 42 tests pass and it pushed to main.")
    radio, parts = make(FakeMic(silence(), silence()), [], events=[Event("done", backend, 400)], teller=teller)
    radio.poll()
    told_news(radio)
    radio.step()
    assert parts["voice"].said == ["Backend is done: All 42 tests pass and it pushed to main."]
    assert teller.asked == [("Backend", backend.last_text)]


def test_without_the_tellers_answer_a_turn_is_told_by_its_first_words():
    backend = Session(id="b1", title="Backend", last_text="All 42 tests pass. Coverage is 91%.")
    radio, parts = make(FakeMic(silence(), silence()), [], events=[Event("done", backend, 400)],
                        teller=FakeTeller(None))
    radio.poll()
    told_news(radio)
    radio.step()
    assert parts["voice"].said == ["Backend is done: All 42 tests pass."]
    waiting = Session(id="d1", title="Docs", last_text="Push them to main?")
    teller = FakeTeller("Docs wants a push.")
    radio, parts = make(FakeMic(silence(), silence()), [], events=[Event("waiting", waiting, 30)], teller=teller)
    radio.poll()
    radio.step()
    assert parts["voice"].said == ["Docs is waiting for you: Push them to main?"] and teller.asked == []  # its question, as asked


def test_walkie_says_its_own_phrases_in_the_language_you_speak():
    radio, parts = make(FakeMic(wake_frame(), voice(), voice()), [])
    parts["listener"] = FakeListener(["тут"], language="ru")
    radio = Radio(**parts, open_line_s=0.3, language="en")  # set to English, heard in Russian: Russian
    radio.step()
    assert parts["voice"].said == ["На связи."]
    english, parts = make(FakeMic(), [])
    english.say("Sent to Backend.")
    assert parts["voice"].said == ["Sent to Backend."]  # nothing set, nothing heard: English
    russian, parts = make(FakeMic(), [], language="ru")
    russian.say("Sent to Backend.")
    assert parts["voice"].said == ["Отправил в Backend."]  # WALKIE_LANGUAGE=ru before a word is heard
    russian.say(russian.ack)  # «Слушаю.» is no answer «repeat» says again
    assert parts["voice"].said[-1] == "Слушаю." and russian._last_said == "Отправил в Backend."

