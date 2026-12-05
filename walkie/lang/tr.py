"""Turkish (Türkçe): the words walkie's checks look for — what each key holds, walkie/lang/__init__.py says.

Turkish says «not» inside the verb: «gönder» is «send», «gönderme» «don't send». So its orders are whole words only —
«gönder», «söyle», «sor» — and never a stem with an ending, which would take the «not» along. Its few «not» words
(«asla», «değil») are its negations.
"""

_MODEL = r"(?P<model>opus|sonnet|haiku|fable)"

WORDS = {
    "asks": {
        "send": [r"gönder", r"gönderin", r"yolla", r"söyle", r"ilet", r"sor", r"rica et"],
        "stop": [r"durdur", r"dur", r"iptal et"],
        "new": [r"yeni", r"başlat"],
        "senior": [r"senior", r"kıdemli"],
        "close": [r"kapat"],
        "pin": [r"sabitle", r"iğnele"],
        "unpin": [r"sabitlemeyi kaldır"],
        "save": [r"kaydet"],
        "open": [r"aç", r"göster"],
        "type": [r"yaz", r"yapıştır", r"ekle"],
    },
    "negations": [r"asla", r"hiç", r"değil"],
    "not_sent": [r"(?:ben|kendim) gönderirim", r"gönderme", r"göndermeden"],
    "local": {
        "quiet": [r"sessiz ol", r"sus", r"sessiz"],
        "speak": [r"konuşabilirsin", r"tekrar konuş"],
        "there": [r"orada mısın", r"burada mısın", r"beni duyuyor musun"],
        "repeat": [r"tekrarla", r"tekrar et", r"ne dedin"],
        "go_on": [r"devam et", r"devam"],
        "files_off": [r"dosya erişimini (?:kapat|engelle)"],
        "brain": [rf"{_MODEL} ile düşün", rf"(?:beynini|modelini) {_MODEL} yap"],
        "dictate": [r"(?:(?P<name>.+) için )?(?:not al|dikte ediyorum|yazdıracağım)"],
        "verbatim": [r"(?:(?P<name>.+) )?kelimesi kelimesine oku"],
        "retry": [r"tekrar dene", r"yeniden dene"],
        "undo": [r"dur", r"bekle", r"o değil", r"iptal"],
        "end": [r"bu kadar", r"teşekkürler", r"teşekkür ederim", r"sağ ol", r"görüşürüz", r"hoşça kal"],
    },
}
