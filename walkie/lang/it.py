"""Italian (italiano): the words walkie's checks look for — what each key holds, walkie/lang/__init__.py says.

Orders only. «manda» and «ferma» are also «he sends / stops»: they count with whom or what they go to («manda al
backend», «ferma il backend»); «digli», «chiedigli», «fermalo» are orders alone.
"""

_MODEL = r"(?P<model>opus|sonnet|haiku|fable)"
_TO = r"(?:a|al|allo|alla|ai|agli|alle)"

WORDS = {
    "asks": {
        "send": [rf"manda {_TO}", r"mandagli", r"mandale", rf"invia {_TO}", r"inviagli", r"inviale", r"digli",
                 r"dille", rf"di' {_TO}", rf"dì {_TO}", r"chiedigli", r"chiedile", rf"chiedi {_TO}", r"passagli",
                 r"scrivigli", r"scrivile", r"avvisalo", r"avvisala"],
        "stop": [r"fermalo", r"fermala", r"ferma (?:il|la|lo|l')", r"interrompi", r"annulla"],
        "new": [r"nuova", r"nuovo", r"avvia", r"inizia", r"crea", r"apri una nuova"],
        "senior": [r"senior"],
        "close": [r"chiudi", r"chiudilo", r"chiudila"],
        "pin": [r"fissa", r"fissala", r"fissalo", r"appunta"],
        "unpin": [r"sblocca", r"sgancia", r"togli il fissaggio"],
        "save": [r"salva", r"salvalo", r"salvali", r"salvala"],
        "open": [r"apri", r"aprilo", r"aprila", r"mostra", r"mostrami", r"fammi vedere"],
        "type": [r"digita", r"scrivilo", r"incolla", r"inserisci"],
    },
    "negations": [r"non", r"mai", r"né"],
    "not_sent": [r"lo (?:mando|invio) io", r"non (?:mandarlo|inviarlo|mandare|inviare)", r"senza inviare"],
    "local": {
        "quiet": [r"silenzio", r"stai zitto", r"zitto", r"taci", r"stai in silenzio"],
        "speak": [r"puoi parlare(?: di nuovo)?", r"parla di nuovo", r"puoi tornare a parlare"],
        "there": [r"ci sei", r"sei (?:lì|ancora lì)", r"mi senti"],
        "repeat": [r"ripeti(?: per favore)?", r"cosa hai detto", r"di nuovo"],
        "go_on": [r"continua", r"vai avanti", r"prosegui", r"il prossimo"],
        "files_off": [r"(?:chiudi|blocca|togli) l'accesso ai file"],
        "brain": [rf"pensa con {_MODEL}", rf"passa (?:il tuo cervello|il tuo modello) a {_MODEL}"],
        "dictate": [r"(?:prendi nota|annota|ti detto|detto io)(?: per (?P<name>.+))?"],
        "verbatim": [r"leggi(?:lo|la)? (?:parola per parola|testualmente|per intero)(?: (?P<name>.+))?"],
        "retry": [r"riprova", r"prova di nuovo", r"prova ancora"],
        "undo": [r"fermo", r"aspetta", r"non quello", r"annulla", r"perché l'hai mandato"],
        "end": [r"è tutto(?: grazie)?", r"grazie", r"ciao", r"a dopo", r"basta così"],
    },
}
