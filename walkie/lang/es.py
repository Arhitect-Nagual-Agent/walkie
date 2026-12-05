"""Spanish (español): the words walkie's checks look for — what each key holds, walkie/lang/__init__.py says.

Orders only, in the forms Spanish gives them — «envía», «dile», «pregúntale» — never a past («enviaste») or a present
(«envía» is both: the order counts, a question about it is asked again by walkie's own checks); «para» («stop» and
«for») is left out: a stop said with it is asked about.
"""

_MODEL = r"(?P<model>opus|sonnet|haiku|fable)"

WORDS = {
    "asks": {
        # «envía» and «manda» are also «he sends» («el backend manda un error»): they count with whom or what they send
        "send": [r"env[ií]a (?:a|al|esto|eso)", r"env[ií]ale", r"env[ií]alo", r"env[ií]aselo",
                 r"manda (?:a|al|esto|eso)", r"m[aá]ndale", r"m[aá]ndalo",
                 r"m[aá]ndaselo", r"dile", r"d[ií]gale", r"d[ií]selo", r"preg[uú]ntale", r"p[ií]dele", r"p[aá]sale",
                 r"escr[ií]bele", r"av[ií]sale", r"comun[ií]cale"],
        "stop": [r"det[eé]n", r"det[eé]nlo", r"det[eé]nla", r"p[aá]rale", r"p[aá]ralo", r"p[aá]rala", r"aborta",
                 r"interrumpe", r"frena"],
        "new": [r"nueva", r"nuevo", r"inicia", r"arranca", r"empieza", r"crea", r"lanza"],
        "senior": [r"s[eé]nior"],
        "close": [r"cierra", r"ci[eé]rrala", r"ci[eé]rralo"],
        "pin": [r"fija", r"f[ií]jala", r"f[ií]jalo", r"ancla", r"[aá]nclala", r"[aá]nclalo"],
        "unpin": [r"desfija", r"desf[ií]jala", r"desf[ií]jalo", r"desancla", r"suelta"],
        "save": [r"guarda", r"gu[aá]rdalo", r"gu[aá]rdalos", r"gu[aá]rdalas"],
        "open": [r"abre", r"[aá]brela", r"[aá]brelo", r"mu[eé]strame", r"mu[eé]strala", r"ens[eé][ñn]ame"],
        "type": [r"teclea", r"tecl[eé]alo", r"pega", r"p[eé]galo", r"inserta", r"ins[eé]rtalo", r"escr[ií]belo"],
    },
    "negations": [r"no", r"nunca", r"jam[aá]s", r"tampoco"],
    "not_sent": [r"lo env[ií]o yo", r"yo lo env[ií]o", r"no lo env[ií]es", r"no env[ií]es", r"sin enviar",
                 r"sin mandar", r"no lo mandes"],
    "local": {
        "quiet": [r"silencio", r"c[aá]llate", r"calla", r"no hables", r"guarda silencio", r"qu[eé]date callado"],
        "speak": [r"(?:ya )?puedes hablar(?: de nuevo| otra vez)?", r"habla de nuevo", r"vuelve a hablar"],
        "there": [r"(?:est[aá]s|sigues) ah[ií]", r"me (?:oyes|escuchas)", r"est[aá]s ah[ií] todav[ií]a"],
        "repeat": [r"rep[ií]te(?:lo)?(?: por favor)?", r"qu[eé] dijiste", r"no te o[ií]", r"otra vez"],
        "go_on": [r"sigue", r"contin[uú]a", r"termina", r"siguiente"],
        "files_off": [r"(?:cierra|bloquea|quita|apaga) el acceso a (?:los |mis )?archivos"],
        "brain": [rf"piensa (?:con|en) {_MODEL}", rf"(?:cambia|pon) tu (?:cerebro|modelo) (?:a|en) {_MODEL}",
                  rf"p[aá]sate a {_MODEL}"],
        "dictate": [r"(?:toma nota|apunta|voy a dictar|te dicto)(?: (?:para|a) (?P<name>.+))?"],
        "verbatim": [r"(?:l[eé]e(?:lo|me)?) (?:palabra por palabra|tal cual|textualmente|entero)(?: (?P<name>.+))?"],
        "retry": [r"int[eé]ntalo de nuevo", r"prueba otra vez", r"vuelve a intentarlo", r"reint[eé]ntalo"],
        "undo": [r"para", r"espera", r"no eso", r"cancela eso", r"det[eé]nte", r"por qu[eé] lo enviaste"],
        "end": [r"eso es todo(?: gracias)?", r"gracias", r"adi[oó]s", r"hasta luego", r"chao", r"listo gracias",
                r"nada m[aá]s"],
    },
}
