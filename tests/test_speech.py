"""An answer the model is still writing, said as it comes (ElevenLabs' own agents start speaking «after receiving
enough words and a comma from the language model, rather than waiting for complete sentences»).

The model's words go to the voice by whole words, cleaned as a whole answer would be (walkie.brain.for_speech): a key
cut in two by the stream never reaches ElevenLabs half-hidden, a voice tag in pieces is one tag, a JSON after the words
is not said. Your voice over it: what you heard is known by the timing of each character. The voice's socket is a fake
here."""
import threading
import time

from walkie.brain import for_speech
from walkie.redact import HIDDEN
from walkie.speech import Speech

KEY = "sk-ant-api03-" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4"


class Stream:
    """The voice's socket: what it was fed, flushed, ended, closed; ``timing`` — characters begun by a moment."""

    def __init__(self, timing=None):
        self.fed, self.events, self.ended, self.closed = [], [], False, False
        self._timing = timing

    def feed(self, text):
        self.fed.append(text)
        self.events.append(("feed", text))

    def flush(self):
        self.events.append(("flush", None))

    def end(self):
        self.ended = True

    def close(self):
        self.closed = True

    def spoken(self, played_s):
        return self._timing(played_s) if self._timing is not None else None

    @property
    def said(self):
        return "".join(self.fed)


def speech(stream=None, **kw):
    stream = stream if stream is not None else Stream()
    return Speech(stream=stream, clean=lambda text: for_speech(text, None), **kw), stream


def in_pieces(s, text, size=5):
    """As a model writes it: a few characters at a time."""
    for at in range(0, len(text), size):
        s.add(text[at:at + size])


def test_the_models_words_go_to_the_voice_by_whole_words_as_they_come():
    s, stream = speech()
    s.add("The backend is idl")
    assert stream.said == "The backend is"  # «idl…» is not a word yet
    s.add("e, docs are wai")
    assert stream.said == "The backend is idle, docs are"
    s.add("ting.")
    s.end()
    assert stream.said == "The backend is idle, docs are waiting." and stream.ended
    assert s.text() == "The backend is idle, docs are waiting." and s.done


def test_a_key_cut_in_two_by_the_stream_never_reaches_the_voice():
    s, stream = speech()
    s.add("The key " + KEY[:14])
    s.add(KEY[14:] + " is in the file.")
    s.end()
    assert "sk-ant" not in stream.said and "A1b2" not in stream.said
    assert HIDDEN in stream.said and stream.said.endswith("is in the file.")


def test_a_voice_tag_in_pieces_is_one_tag_and_a_second_one_is_dropped():
    s, stream = speech()
    s.add("[dead")
    s.add("pan] At it again")
    s.add(", [chuckles] third hour.")
    s.end()
    assert stream.said == "[deadpan] At it again, third hour."


def test_markdown_code_and_links_are_not_said():
    s, stream = speech()
    s.add("See **README** and [the docs](https://example.com/docs) ")
    s.add("```python\nprint(1)\n``` like that.")
    s.end()
    assert stream.said == "See README and the docs like that."


def test_a_json_after_the_words_is_neither_said_nor_done_but_kept():
    s, stream = speech()
    s.add("Opening it now. ")
    s.add('{"actions": [{"tool": "show_session", "session": "Docs"}]}')
    s.end()
    assert stream.said == "Opening it now." and s.text() == "Opening it now."
    assert s.unsaid.startswith('{"actions"')


def test_a_long_answer_ends_at_the_first_sentence_end_past_its_limit():
    # words go out as they come, so «the last sentence end within the limit» is already behind: the answer ends at the
    # first sentence end past the soft limit, and the voice is told at once that this is all
    s, stream = speech(limit=30, hard=200)
    in_pieces(s, "The first one is short. The second one is a bit longer. The third is extra. And a fourth.")
    assert stream.said == "The first one is short. The second one is a bit longer." and stream.ended
    s.end()
    assert s.text() == "The first one is short. The second one is a bit longer."


def test_an_answer_with_no_sentence_end_stops_at_a_word_by_the_hard_limit():
    s, stream = speech(limit=20, hard=40)
    in_pieces(s, "one word after another without a single stop and no end in sight at all ")
    assert stream.said == "one word after another without a single" and stream.ended


def test_a_list_marker_is_never_said():
    # the cleaning takes a line's «- » or «1. » away only once the line has its words: sent before that, the marker
    # would be said for good
    for raw, said in (("Backend is done.\n- Docs waits for you.", "Backend is done. Docs waits for you."),
                      ("1. The first is done.\n2. The second waits.", "The first is done. The second waits."),
                      ("# Summary\nAll pushed.", "Summary All pushed.")):
        s, stream = speech()
        in_pieces(s, raw, size=3)
        s.end()
        assert stream.said == said and s.text() == said, raw


def test_a_number_that_ends_a_sentence_is_said():
    s, stream = speech()
    in_pieces(s, "Sessions now: 7. Two wait. ", size=4)
    s.end()
    assert stream.said == "Sessions now: 7. Two wait."


def test_when_the_cleaning_changes_its_mind_no_word_is_cut_in_half():
    def fickle(text):
        return (text.replace("one two", "two") if "three" in text else text).strip()
    stream = Stream()
    s = Speech(stream=stream, clean=fickle)
    s.add("one two ")
    s.add("three four ")
    s.end()
    assert stream.said == "one two two three four" and s.text() == stream.said


def test_a_cleaning_that_fails_says_nothing_of_that_text_and_breaks_nothing():
    # what is not cleaned is not said: an uncleaned text may hold a key
    def broken(text):
        if "key" in text:
            raise ValueError("boom")
        return text
    stream = Stream()
    s = Speech(stream=stream, clean=broken)
    s.add("Backend is done. ")
    s.add("And the key is ")
    s.end()
    assert stream.said == "Backend is done." and stream.ended and s.done


def test_a_sentence_end_makes_the_voice_make_what_it_has():
    # ElevenLabs: «flush at the end of complete sentences — better audio and responsiveness»
    s, stream = speech()
    s.add("The backend does nothing. Docs ")
    s.add("are silent for an hour. ")
    s.end()
    kinds = [kind for kind, _ in stream.events]
    assert kinds.count("flush") == 2
    assert stream.events[kinds.index("flush") - 1] == ("feed", "The backend does nothing.")


def test_an_answer_that_broke_off_says_what_there_is():
    s, stream = speech()
    s.add("The backend works, ")
    s.add("two hours alrea")
    s.end(failed=True)
    assert s.failed and stream.ended and stream.said == "The backend works, two hours alrea"


def test_your_voice_cuts_it_and_what_you_heard_is_known_by_the_characters_timing():
    # ElevenLabs' agents cut the answer in the conversation's memory to what was said, the same way
    text = "The backend is idle. Docs wait for you. Codex writes code."
    stream = Stream(timing=lambda played_s: 26 if played_s >= 2.0 else 0)  # «The backend is idle. Docs »
    s, _ = speech(stream)
    s.add(text + " ")
    s.end()
    heard = s.cut(2.4)
    assert heard == "The backend is idle. Docs" and s.heard == heard
    assert s.rest() == "Docs wait for you. Codex writes code."  # from the sentence you cut it in
    assert stream.closed


def test_a_cut_before_the_model_has_finished_keeps_its_words_for_later():
    stream = Stream(timing=lambda played_s: 4)  # «The » has begun, «backend» not yet
    s, _ = speech(stream)
    s.add("The backend is ")
    assert s.cut(0.5) == "The"
    s.add("idle. Docs wait.")  # the model writes on: not said, but kept
    s.end()
    assert stream.said == "The backend is" and stream.closed and not stream.ended
    assert s.text() == "The backend is idle. Docs wait." and s.rest() == s.text()


def test_without_timings_what_you_heard_is_counted_by_time():
    s, _ = speech(Stream(timing=None))
    s.add("The backend is idle. Docs wait for you. ")
    s.end()
    assert s.cut(1.0) == "The backend is"  # about fourteen characters a second


def test_an_answer_not_to_be_said_stops_the_voice():
    s, stream = speech()
    s.add("The backend does nothing. ")
    s.cancel()
    s.add("Docs are silent. ")
    s.end()
    assert stream.closed and stream.said == "The backend does nothing." and not stream.ended


def test_the_whole_text_is_waited_for_and_after_the_wait_what_there_is():
    s, _ = speech()
    s.add("The backend does ")
    started = time.monotonic()
    assert s.text(timeout=0.2) == "The backend does" and time.monotonic() - started >= 0.15
    threading.Timer(0.1, lambda: (s.add("nothing."), s.end())).start()
    assert s.text(timeout=3) == "The backend does nothing."


def test_when_its_first_words_came_is_kept():
    ticks = iter([5.0, 6.0, 7.0])
    s, _ = speech(clock=lambda: next(ticks))
    s.add("   ")
    assert s.first_at is None
    s.add("The ")
    assert s.first_at == 5.0


def test_without_a_socket_the_text_is_still_gathered():
    s = Speech(stream=None, clean=lambda text: for_speech(text, None))
    s.add("The backend does nothing. ")
    s.end()
    assert s.text() == "The backend does nothing." and s.stream is None
