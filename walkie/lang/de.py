"""German (Deutsch): the words walkie's checks look for — what each key holds, walkie/lang/__init__.py says.

Orders only: «schick», «sag», «frag» — not «sage» or «frage» («ich sage», «die Frage»), not a bare «halt» (a filler
word as often as «stop»: a stop said with it is asked about).
"""

_MODEL = r"(?P<model>opus|sonnet|haiku|fable)"

WORDS = {
    "asks": {
        "send": [r"schick", r"schicke", r"schick's", r"sag", r"sag's", r"frag", r"richte aus", r"leite weiter",
                 r"gib weiter", r"teil (?:ihm|ihr|ihnen) mit", r"bitte (?:ihn|sie)"],
        "stop": [r"stopp", r"stoppe", r"halt an", r"halte an", r"brich ab", r"unterbrich", r"beende"],
        "new": [r"neue", r"neuen", r"neues", r"starte", r"öffne eine neue"],
        "senior": [r"senior"],
        "close": [r"schlie(?:ß|ss)", r"schlie(?:ß|ss)e", r"mach (?:\w+ )?zu"],
        "pin": [r"pinne", r"pinn", r"hefte (?:\w+ )?an", r"fixiere"],
        "unpin": [r"entpinne", r"löse", r"lös"],
        "save": [r"speicher", r"speichere", r"sichere"],
        "open": [r"öffne", r"zeig", r"zeig mir"],
        "type": [r"tipp", r"tippe", r"füg (?:\w+ )?ein", r"füge (?:\w+ )?ein", r"gib (?:\w+ )?ein", r"trag (?:\w+ )?ein"],
    },
    "negations": [r"nicht", r"nie", r"niemals", r"kein", r"keine", r"keinen"],
    "not_sent": [r"ich schick(?:e)? (?:es|das) selbst", r"ich sende (?:es|das) selbst", r"nicht (?:senden|schicken)",
                 r"schick (?:es|das) nicht", r"ohne zu senden"],
    "local": {
        "quiet": [r"sei still", r"ruhe", r"still", r"psst", r"sei ruhig"],
        "speak": [r"du kannst wieder (?:reden|sprechen)", r"sprich wieder", r"du darfst wieder reden"],
        "there": [r"bist du (?:noch )?da", r"hörst du mich"],
        "repeat": [r"wiederhol(?:e)?(?: das)?(?: bitte)?", r"nochmal", r"was hast du gesagt"],
        "go_on": [r"weiter", r"mach weiter", r"fahr fort", r"lies weiter"],
        "files_off": [r"(?:sperre|schlie(?:ß|ss)e|beende) den dateizugriff", r"kein zugriff auf (?:meine )?dateien"],
        "brain": [rf"denk(?:e)? mit {_MODEL}", rf"wechsle (?:dein gehirn|dein modell) (?:zu|auf) {_MODEL}",
                  rf"denk(?:e)? auf {_MODEL}"],
        "dictate": [r"(?:notiere|schreib mit|ich diktiere|mitschreiben)(?: für (?P<name>.+))?"],
        "verbatim": [r"lies (?:es |das )?wörtlich(?: vor)?(?: (?P<name>.+))?",
                     r"lies (?:es |das )?vollständig vor(?: (?P<name>.+))?"],
        "retry": [r"versuch(?:e)? es (?:nochmal|erneut|noch einmal)", r"nochmal versuchen"],
        "undo": [r"stopp", r"warte", r"nicht das", r"halt", r"warum hast du das geschickt"],
        "end": [r"das war'?s(?: danke)?", r"danke", r"tschüss", r"tschüs", r"ende", r"das ist alles"],
    },
}
