"""Every language (0.3.0): English and Russian are built in, any other speaks through a file of its own in walkie/lang —
and a «yes» to walkie's own question is a yes in any of them, said whole; a «no» at its start drops the question."""
import pytest

from walkie.radio import CANCEL, YES


@pytest.mark.parametrize("said", ["sí", "Sí, claro.", "oui", "ja", "Ja, bitte", "jasne", "так", "evet", "vâng", "có",
                                  "はい", "好的", "是的", "네", "نعم", "हाँ", "sim", "ναι", "kyllä", "igen", "ano", "iya",
                                  "da", "ใช่", "כן", "bien sûr"])
def test_a_yes_in_any_language_is_a_yes(said):
    assert YES.match(said), said


@pytest.mark.parametrize("said", ["no, para", "non merci", "nein danke", "nie", "ні", "hayır", "không", "いいえ",
                                  "不要", "아니요", "لا", "नहीं", "não", "nej", "όχι", "ei", "nem", "tidak", "ไม่"])
def test_a_no_in_any_language_drops_the_question(said):
    assert CANCEL.match(said), said


@pytest.mark.parametrize("said", ["sí, y dile también a docs", "好像不对", "ja aber nein", "yes and no", "oui mais non",
                                  "はい、でも待って"])
def test_a_yes_with_other_words_is_no_yes(said):
    assert not YES.match(said), said


def test_a_no_of_one_language_is_never_a_yes_of_another():
    # Polish «tak» is «yes», Malay «tak» is «no»: a false «yes» acts, a missed one only asks again — «jasne» does it
    from walkie import lang

    assert not {w.lower() for w in lang.listed("yes")} & {w.lower() for w in lang.listed("no")}
    assert not YES.match("tak") and CANCEL.match("tak")


@pytest.mark.parametrize("said", ["nie zapomnij o testach", "ne touche pas au backend", "non è finito", "nein, aber"])
def test_a_dictation_that_starts_with_a_no_word_is_no_no(said):
    # in a language besides English and Russian a «no» drops walkie's question only as the whole answer
    assert not CANCEL.match(said), said


def test_every_language_file_holds_only_what_walkie_reads():
    from walkie import lang
    from walkie.brain import ASKS
    from walkie.radio import LOCAL

    assert lang.CODES, "no language file at all"
    for code, file in lang.FILES.items():
        assert set(file.WORDS) <= {"asks", "negations", "not_sent", "local"}, code
        assert set(file.WORDS.get("asks", {})) <= set(ASKS) and set(file.WORDS.get("local", {})) <= set(LOCAL), code
    for kind, pattern in lang.phrases():  # what walkie.radio reads of a phrase is there
        if kind in ("dictate", "verbatim"):
            assert "name" in pattern.groupindex, pattern.pattern
        if kind == "brain":
            assert "model" in pattern.groupindex, pattern.pattern


# --- Spanish (walkie/lang/es.py): its words for walkie's checks ---

@pytest.mark.parametrize("kind, said", [
    ("send", "dile al backend que corra los tests"), ("send", "mándale a docs: revisa el README"),
    ("send", "envía al backend: corre los tests"), ("send", "pregúntale al backend por qué falla"),
    ("stop", "detén el backend"), ("new", "abre una nueva sesión"), ("close", "cierra app.py"),
    ("save", "guarda todo"), ("open", "abre app.py"), ("type", "teclea en el backend: corre los tests"),
    ("pin", "fija la pestaña del backend"), ("senior", "pregúntale al senior qué falta"),
])
def test_spanish_asks_as_english_does(kind, said):
    from walkie.brain import asks

    assert asks(kind, said), said


@pytest.mark.parametrize("kind, said", [
    ("send", "¿le enviaste los tests al backend?"),  # a past: it tells, it asks nothing
    ("send", "no le mandes nada al backend"),
    ("stop", "manda esto para el backend"),  # «para» is «for» as often as «stop»: no ask — a stop is asked about
    ("send", "el backend dijo que todo pasa"),
    ("send", "esto es para el backend"),  # «for»: no order
    ("new", "no necesito una nueva sesión"),  # a «no» in its clause
    ("send", "el comandante ya terminó"),  # «manda» inside a word is no word
])
def test_spanish_that_asks_nothing_is_no_ask(kind, said):
    from walkie.brain import asks

    assert not asks(kind, said), said


def test_spanish_says_i_will_send_it_myself():
    from walkie.brain import NOT_SENT

    assert NOT_SENT.search("teclea en el backend: corre los tests, lo envío yo") and NOT_SENT.search("no lo envíes")

