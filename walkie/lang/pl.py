"""Polish (polski): the words walkie's checks look for — what each key holds, walkie/lang/__init__.py says.

Orders only: «wyślij», «powiedz», «zapytaj» — not «wysłałeś» (you sent). Polish «tak» is «yes», but Malay's «tak» is
«no»: a «yes» is «jasne» or «dawaj» (walkie/lang/_yes_no.py).
"""

_MODEL = r"(?P<model>opus|sonnet|haiku|fable)"

WORDS = {
    "asks": {
        "send": [r"wyślij", r"wyślijcie", r"powiedz", r"przekaż", r"zapytaj", r"poproś", r"napisz", r"daj znać"],
        "stop": [r"zatrzymaj", r"przerwij", r"anuluj"],
        "new": [r"nową", r"nowy", r"nowa", r"nowe", r"utwórz", r"uruchom", r"zacznij"],
        "senior": [r"senior\w*"],
        "close": [r"zamknij"],
        "pin": [r"przypnij"],
        "unpin": [r"odepnij"],
        "save": [r"zapisz"],
        "open": [r"otwórz", r"pokaż"],
        "type": [r"wpisz", r"wklej", r"wstaw"],
    },
    "negations": [r"nie", r"nigdy"],
    "not_sent": [r"sam (?:wyślę|to wyślę)", r"wyślę sam", r"nie wysyłaj", r"bez wysyłania"],
    "local": {
        "quiet": [r"cisza", r"bądź cicho", r"zamilcz", r"milcz"],
        "speak": [r"możesz (?:znowu )?mówić", r"mów znowu"],
        "there": [r"jesteś (?:tam|tu|tutaj)", r"słyszysz mnie"],
        "repeat": [r"powtórz(?: proszę)?", r"co powiedziałeś", r"jeszcze raz"],
        "go_on": [r"kontynuuj", r"dalej", r"czytaj dalej"],
        "files_off": [r"(?:zablokuj|zamknij|wyłącz) dostęp do plików"],
        "brain": [rf"myśl (?:na|z|przez) {_MODEL}", rf"przełącz się na {_MODEL}"],
        "dictate": [r"(?:zanotuj|notuj|dyktuję|będę dyktować)(?: (?:dla|do) (?P<name>.+))?"],
        "verbatim": [r"przeczytaj (?:dosłownie|słowo w słowo|w całości)(?: (?P<name>.+))?"],
        "retry": [r"spróbuj (?:jeszcze raz|ponownie|znowu)"],
        "undo": [r"stop", r"czekaj", r"nie to", r"anuluj"],
        "end": [r"to wszystko(?: dzięki)?", r"dzięki", r"dziękuję", r"pa", r"na razie", r"cześć"],
    },
}
