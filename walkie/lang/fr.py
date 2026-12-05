"""French (français): the words walkie's checks look for — what each key holds, walkie/lang/__init__.py says.

Orders only: «envoie», «dis-lui», «demande-lui» — not a bare «demande» («la demande», a request). French wraps a «not»
around its verb («ne lui envoie pas»): the «ne» before it is enough.
"""

_MODEL = r"(?P<model>opus|sonnet|haiku|fable)"

WORDS = {
    "asks": {
        # «envoie» is also «it sends» («le backend envoie une erreur»): it counts with whom or what it sends
        "send": [r"envoie (?:à|au|aux|ça|ceci|cela)", r"envoie[- ](?:lui|leur|le|la)", r"dis[- ](?:lui|leur)", r"dis au",
                 r"dis à",
                 r"demande[- ](?:lui|leur)", r"demande au", r"demande à", r"transmets", r"passe[- ](?:lui|leur)",
                 r"écris[- ](?:lui|leur)"],
        "stop": [r"arrête", r"stoppe", r"interromps", r"annule"],
        "new": [r"nouvelle", r"nouveau", r"démarre", r"ouvre une nouvelle"],
        "senior": [r"senior"],
        "close": [r"ferme", r"ferme[- ](?:le|la)"],
        "pin": [r"épingle", r"épingle[- ](?:le|la)"],
        "unpin": [r"désépingle", r"détache"],
        "save": [r"enregistre", r"sauvegarde"],
        "open": [r"ouvre", r"ouvre[- ](?:le|la)", r"montre", r"montre[- ]moi", r"affiche"],
        "type": [r"saisis", r"insère", r"colle", r"écris[- ](?:le|la)"],
    },
    "negations": [r"ne", r"n(?=')", r"pas", r"jamais"],  # «n'envoie pas»: the «n» before its apostrophe
    "not_sent": [r"je l'enverrai moi[- ]même", r"je l'envoie moi[- ]même", r"ne l'envoie pas", r"n'envoie pas",
                 r"sans (?:l')?envoyer"],
    "local": {
        "quiet": [r"silence", r"tais toi", r"chut", r"tais toi s'il te plaît"],
        "speak": [r"tu peux (?:reparler|parler à nouveau|parler de nouveau)", r"parle à nouveau", r"tu peux parler"],
        "there": [r"(?:tu es|t'es) (?:là|toujours là)", r"tu m'entends", r"est ce que tu m'entends"],
        "repeat": [r"répète(?: ça| s'il te plaît)?", r"redis(?: le| ça)?", r"qu'est ce que tu as dit", r"pardon"],
        "go_on": [r"continue", r"la suite", r"suivant", r"continue de lire"],
        "files_off": [r"(?:ferme|coupe|bloque) l'accès aux fichiers"],
        "brain": [rf"pense avec {_MODEL}", rf"passe (?:ton cerveau|ton modèle) (?:à|sur|en) {_MODEL}",
                  rf"réfléchis avec {_MODEL}"],
        "dictate": [r"(?:prends note|note ça|je vais dicter|je dicte)(?: pour (?P<name>.+))?"],
        "verbatim": [r"lis (?:le |la |ça )?mot (?:à|pour) mot(?: (?P<name>.+))?",
                     r"lis (?:le |la )?(?:en entier|tel quel|intégralement)(?: (?P<name>.+))?"],
        "retry": [r"réessaie", r"essaie encore", r"essaie à nouveau", r"recommence"],
        "undo": [r"stop", r"attends", r"pas ça", r"annule ça", r"arrête", r"pourquoi tu as envoyé ça"],
        "end": [r"c'est tout(?: merci)?", r"merci", r"au revoir", r"salut", r"à plus", r"ça suffit"],
    },
}
