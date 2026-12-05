"""Languages besides English and Russian (0.3.0): one file each, ``walkie/lang/<code>.py`` — the code Scribe and
WALKIE_LANGUAGE use (es, de, ja…) — with the words walkie's checks look for in that language. English and Russian are
built into walkie.brain and walkie.radio; a file here only adds to them. «Yes», «no» and the polite words around them,
for some seventy languages, are in ``_yes_no``.

A language with no file is heard in safe mode (walkie.brain): nothing is done on the model's word alone — walkie asks
first («Stop Docs?») — and a «yes» in that language does it.

A file holds ``WORDS``, every key optional, each value a list of regular expressions («envía\\w*» for every ending):

* ``asks`` — {kind: [...]}: a word that asks for an action — send, stop, new, senior, close, pin, unpin, save, open,
  type (as walkie.brain.ASKS). Only a form that asks: an order, never a past or a question («envía», not «envía\\w*»,
  which is «enviaste» — you sent — too), and never a word that means something else as often (Spanish «para» is
  «stop» and «for»: left out, a phrase with it is asked about instead);
* ``negations`` — [...]: a «not»; an asking word after one in its clause asks nothing («no le digas…»);
* ``not_sent`` — [...]: «I'll send it myself», «don't send»: a text is only typed into the session's box;
* ``local`` — {kind: [...]}: the short phrases walkie does itself, the phrase whole (as walkie.radio.LOCAL: quiet,
  speak, there, repeat, go_on, files_off, brain, dictate, verbatim, retry, undo, end), lowercase, punctuation left out;
  ``dictate`` and ``verbatim`` hold a group ``(?P<name>…)`` (optional) for the session, ``brain`` one ``(?P<model>…)``;

and ``SPACED = False`` for a language written without spaces: its words are matched with no word boundary.
"""
from __future__ import annotations

import importlib
import pkgutil
import re

from walkie.lang._yes_no import UNSPACED
from walkie.lang._yes_no import WORDS as YES_NO

BUILT_IN = ("en", "ru")
CODES = tuple(sorted(name for _, name, package in pkgutil.iter_modules(__path__)
                     if not package and not name.startswith("_")))
FILES = {code: importlib.import_module(f"{__name__}.{code}") for code in CODES}
# Scribe may name a language by its three letters (ISO 639-3): those of the languages walkie has words for
THREE = {"eng": "en", "rus": "ru", "spa": "es", "por": "pt", "fra": "fr", "fre": "fr", "deu": "de", "ger": "de",
         "ita": "it", "ukr": "uk", "pol": "pl", "tur": "tr", "vie": "vi", "ind": "id", "hin": "hi", "jpn": "ja",
         "zho": "zh", "chi": "zh", "cmn": "zh", "kor": "ko"}


# how a word sounds, across alphabets (0.3.0, the radio's): «Тектон» is «Tecton», «бэкенд» «Backend», «мастер» «master»
CYRILLIC = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяіїєґ",
                    ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "i", "k", "l", "m", "n", "o", "p", "r", "s",
                     "t", "u", "f", "h", "ts", "ch", "sh", "sch", "", "y", "", "e", "yu", "ya", "i", "i", "e", "g"],
                    strict=True))
SOUNDS = (("ph", "f"), ("ck", "k"), ("c", "k"), ("q", "k"), ("x", "ks"), ("w", "v"), ("j", "dzh"), ("y", "i"))


def cyrillic(word: str) -> bool:
    return any("Ѐ" <= letter <= "ӿ" for letter in word)


def sounds(word: str) -> str:
    """A word as it sounds, in Latin letters: Cyrillic transliterated, then c/ck/q → k, x → ks, w → v, j → dzh, y → i."""
    latin = "".join(CYRILLIC.get(letter, letter) for letter in word.lower())
    for written, said in SOUNDS:
        latin = latin.replace(written, said)
    return latin


def code(language: str | None) -> str:
    """A language's two letters, as walkie's files are named: «spa», «es-ES» and «ES» are «es»; "" — unknown."""
    said = (language or "").strip().lower().replace("_", "-").split("-")[0]
    return THREE.get(said, said)


def covered(language: str | None) -> bool:
    """Whether walkie has words of its own for this language: English and Russian, and every language with a file."""
    return code(language) in BUILT_IN or code(language) in FILES


def listed(key: str, kind: str | None = None, spaced: bool | None = None) -> list[str]:
    """Every language's words for one check, as regular expressions: from the files and, for «yes», «no» and
    «polite», from _yes_no (escaped: they are plain words). ``spaced`` — only those of languages written with spaces
    (True) or without them (False); None — all."""
    found: list[str] = []
    for file in FILES.values():
        if spaced is not None and getattr(file, "SPACED", True) is not spaced:
            continue
        value = getattr(file, "WORDS", {}).get(key, {} if kind else [])
        found += value.get(kind, []) if kind else value
    if key in ("yes", "no", "polite"):
        for language, words in YES_NO.items():
            if spaced is None or (language not in UNSPACED) is spaced:
                found += [re.escape(word) for word in words.get(key, [])]
    if key == "yes":  # a «no» of any language is no «yes» of another: Malay «tak» is «no», Polish «tak» is «yes»
        nos = {word.lower() for word in listed("no")}
        found = [word for word in found if word.lower() not in nos]
    return list(dict.fromkeys(found))


def alternatives(key: str, kind: str | None = None, spaced: bool | None = None) -> str:
    """The same as more alternatives for a group already written: «|a|b» — "" when there are none."""
    return "".join(f"|{word}" for word in listed(key, kind, spaced))


def with_words(pattern: re.Pattern, key: str, kind: str | None = None) -> re.Pattern:
    """``pattern`` — English's and Russian's words for a check — and every language's: whole words in a language
    written with spaces, anywhere in one written without."""
    spaced, unspaced = listed(key, kind, spaced=True), listed(key, kind, spaced=False)
    parts = [pattern.pattern, *([rf"\b(?:{'|'.join(spaced)})\b"] if spaced else []),
             *([f"(?:{'|'.join(unspaced)})"] if unspaced else [])]
    return re.compile("|".join(parts), pattern.flags)


def phrases() -> list[tuple[str, re.Pattern]]:
    """Every language's short phrases walkie does itself — (kind, the phrase whole) — each a pattern of its own: a
    phrase may name its session (``name``) or a model (``model``) as walkie.radio.LOCAL's do."""
    return [(kind, re.compile(phrase)) for file in FILES.values()
            for kind, said in getattr(file, "WORDS", {}).get("local", {}).items() for phrase in said]
