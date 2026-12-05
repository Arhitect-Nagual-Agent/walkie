"""Portuguese (português): the words walkie's checks look for — what each key holds, walkie/lang/__init__.py says.

Orders only. «manda», «diz», «fala» are also «he sends / says / speaks» («o backend diz que…»): they count only with
whom they go to («manda pro backend», «diz pra docs»); «envie», «mande», «diga», «pergunte», «peça» are orders alone.
«para» («stop» and «for») is left out: a stop said with it is asked about.
"""

_MODEL = r"(?P<model>opus|sonnet|haiku|fable)"
_TO = r"(?:pr[oa]|pr[oa]s|para o|para a|ao|à)"

WORDS = {
    "asks": {
        "send": [r"envie", r"mande", r"diga", r"fale com", r"pergunte", r"peça", r"passe", rf"manda {_TO}",
                 rf"envia {_TO}", rf"diz {_TO}", rf"fala {_TO}", rf"pergunta {_TO}", rf"pede {_TO}",
                 rf"passa {_TO}", r"avise", rf"avisa {_TO}"],
        "stop": [r"pare", r"interrompa", r"cancele", r"aborte"],
        "new": [r"nova", r"novo", r"inicie", r"comece", r"crie", r"abre uma nova", r"abra uma nova"],
        "senior": [r"s[êe]nior"],
        "close": [r"fecha", r"feche"],
        "pin": [r"fixa", r"fixe"],
        "unpin": [r"desafixa", r"desafixe", r"solte"],
        "save": [r"salva", r"salve", r"grava", r"grave"],
        "open": [r"abre", r"abra", r"mostra", r"mostre"],
        "type": [r"digita", r"digite", r"insere", r"insira"],
    },
    "negations": [r"não", r"nao", r"nunca", r"jamais"],
    "not_sent": [r"eu mesmo (?:envio|mando)", r"eu (?:envio|mando)", r"não (?:envia|envie|manda|mande)",
                 r"sem enviar"],
    "local": {
        "quiet": [r"silêncio", r"silencio", r"fica quieto", r"fique quieto", r"quieto", r"cala a boca"],
        "speak": [r"pode falar(?: de novo)?", r"fala de novo", r"pode voltar a falar"],
        "there": [r"(?:você )?(?:tá|está) aí", r"me ouve", r"(?:tá|está) me ouvindo"],
        "repeat": [r"repete", r"repita", r"o que você disse", r"de novo"],
        "go_on": [r"continua", r"continue", r"segue", r"próximo", r"lê o resto"],
        "files_off": [r"(?:fecha|feche|bloqueia|bloqueie|desliga|desligue) o acesso aos arquivos"],
        "brain": [rf"pensa com {_MODEL}", rf"pense com {_MODEL}",
                  rf"(?:muda|mude|troca|troque) (?:seu cérebro|seu modelo) para {_MODEL}"],
        "dictate": [r"(?:anota|anote|vou ditar|toma nota)(?: (?:para|pro|pra) (?P<name>.+))?"],
        "verbatim": [r"l[eê] (?:palavra por palavra|na íntegra|literalmente|inteiro)(?: (?P<name>.+))?"],
        "retry": [r"tenta de novo", r"tente de novo", r"tenta outra vez", r"tente outra vez"],
        "undo": [r"para", r"pare", r"espera", r"espere", r"não isso", r"cancela isso"],
        "end": [r"é isso", r"só isso", r"obrigad[oa]", r"tchau", r"valeu", r"até mais"],
    },
}
