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
        assert set(file.WORDS) <= {"asks", "negations", "not_sent", "local", "said"}, code
        assert set(file.WORDS.get("said", {})) <= set(lang.SAID), code  # only walkie's own phrases are put in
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


# --- the other languages' files (walkie/lang/<code>.py): what asks, what does not ---

ASKED = [
    ("de", "send", "sag dem backend, es soll die tests laufen lassen"), ("de", "stop", "stopp das backend"),
    ("de", "close", "schließ app.py"), ("de", "type", "tipp ins backend: führe die tests aus"),
    ("fr", "send", "dis au backend de lancer les tests"), ("fr", "stop", "arrête le backend"),
    ("fr", "save", "enregistre tout"), ("fr", "send", "envoie-lui le rapport"),
    ("pt", "send", "manda pro backend rodar os testes"), ("pt", "send", "diga ao backend: rode os testes"),
    ("pt", "stop", "pare o backend"), ("pt", "new", "abre uma nova sessão"),
    ("it", "send", "digli di eseguire i test"), ("it", "send", "manda al backend: esegui i test"),
    ("it", "stop", "ferma il backend"), ("it", "close", "chiudi app.py"),
    ("uk", "send", "надішли бекенду: запусти тести"), ("uk", "stop", "зупини бекенд"), ("uk", "save", "збережи все"),
    ("pl", "send", "powiedz backendowi, żeby puścił testy"), ("pl", "stop", "zatrzymaj backend"),
    ("pl", "open", "otwórz app.py"),
    ("tr", "send", "backend'e testleri çalıştırmasını söyle"), ("tr", "stop", "backend'i durdur"),
    ("tr", "save", "hepsini kaydet"),
    ("vi", "send", "bảo backend chạy test"), ("vi", "stop", "dừng backend"), ("vi", "pin", "ghim tab backend"),
    ("id", "send", "bilang ke backend untuk jalankan tes"), ("id", "stop", "hentikan backend"),
    ("id", "open", "buka app.py"),
]

NOT_ASKED = [
    ("de", "send", "die frage ist, ob es läuft"),  # «Frage», a question, is no order
    ("fr", "send", "la demande est partie"),  # «demande», a request
    ("fr", "send", "ne lui envoie pas ça"), ("fr", "send", "n'envoie ça à personne"),  # a «not» before it
    ("pt", "send", "o backend diz que passou"),  # «diz» — he says
    ("pt", "stop", "isso é para o backend"),  # «para» — for
    ("it", "send", "il backend manda un errore"), ("it", "stop", "il treno si ferma"),  # he sends, it stops
    ("uk", "send", "він уже надіслав тести"),  # a past
    ("pl", "send", "czy już wysłałeś testy"),  # a past
    ("tr", "send", "backend'e gönderme"),  # «don't send»: the «not» is inside the verb
    ("vi", "send", "tôi đã gửi rồi"),  # «đã» — it was sent
    ("id", "send", "sudah kirim ke backend tadi"), ("id", "send", "jangan kirim ke backend"),
    ("en", "new", "Lance said the build is green"), ("en", "type", "the tape is broken"),  # a name, a thing in English
    ("es", "send", "el backend envía un error"), ("es", "send", "el backend manda un error"),  # it sends
    ("fr", "send", "le backend envoie une erreur"),
]


@pytest.mark.parametrize("language, kind, said", ASKED)
def test_every_language_asks_in_its_own_words(language, kind, said):
    from walkie.brain import asks

    assert asks(kind, said), (language, said)


@pytest.mark.parametrize("language, kind, said", NOT_ASKED)
def test_what_asks_nothing_in_a_language_is_no_ask(language, kind, said):
    from walkie.brain import asks

    assert not asks(kind, said), (language, said)


# --- walkie's own words in your language (WORDS["said"]): its phrases put in, a model's and a session's left as they are ---

def test_walkies_own_phrases_are_said_in_your_language():
    from walkie import lang

    assert lang.speak("Sent to Backend.", "ru") == "Отправил в Backend."
    assert lang.speak("Sent to Backend. Stopped Docs.", "rus") == "Отправил в Backend. Остановил Docs."
    assert lang.speak("Backend is done: All 42 tests pass.", "ru") == "Backend: готово — All 42 tests pass."
    assert lang.speak("Docs is waiting for you: Push them to main?", "ru") == "Docs ждёт тебя: Push them to main?"
    assert lang.speak("Send that to Backend API?", "ru") == "Отправить это в Backend API?"
    assert lang.speak("Over.", "ru") == "До связи." and lang.speak("Yes?", "ru") == "Слушаю."


def test_what_is_not_walkies_own_or_has_no_translation_stays_as_it_is():
    from walkie import lang

    assert lang.speak("The backend is halfway through the migration.", "ru") == "The backend is halfway through the migration."
    assert lang.speak("Sent to Backend.", "en") == "Sent to Backend." and lang.speak("Sent to Backend.", "") == "Sent to Backend."
    assert lang.speak("Sent to Backend.", "sw") == "Sent to Backend."  # no file of its words: English
    assert lang.speak("I resent to Backend.", "ru") == "I resent to Backend."  # a phrase only inside another word
    assert lang.speak("The log says Sent to Backend.", "ru") == "The log says Sent to Backend."  # inside a sentence


def test_every_language_says_every_phrase_with_the_same_places():
    from walkie import lang

    for code, file in lang.FILES.items():
        for english, theirs in file.WORDS.get("said", {}).items():
            assert sorted(lang.SLOT.findall(english)) == sorted(lang.SLOT.findall(theirs)), (code, english)

