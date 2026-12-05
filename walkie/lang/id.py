"""Indonesian (bahasa Indonesia): the words walkie's checks look for — what each key holds, walkie/lang/__init__.py says.

Its verbs have no tenses: «sudah kirim» is «sent», «belum» «not yet» — so «sudah», «udah» and «belum» are among its
negations, with «tidak», «jangan», «bukan»: an order after one in its clause asks nothing. «dikirim» (is sent) is
another word than «kirim».
"""

_MODEL = r"(?P<model>opus|sonnet|haiku|fable)"

WORDS = {
    "asks": {
        "send": [r"kirim", r"kirimkan", r"bilang", r"katakan", r"tanya", r"tanyakan", r"minta", r"sampaikan",
                 r"teruskan"],
        "stop": [r"hentikan", r"berhenti", r"batalkan"],
        "new": [r"baru", r"buat", r"mulai"],
        "senior": [r"senior"],
        "close": [r"tutup"],
        "pin": [r"sematkan"],
        "unpin": [r"lepas sematan", r"lepaskan"],
        "save": [r"simpan"],
        "open": [r"buka", r"tampilkan", r"tunjukkan"],
        "type": [r"ketik", r"tempel", r"masukkan"],
    },
    "negations": [r"tidak", r"nggak", r"gak", r"enggak", r"jangan", r"belum", r"bukan", r"sudah", r"udah"],
    "not_sent": [r"(?:saya|aku) kirim sendiri", r"jangan (?:di)?kirim", r"tanpa mengirim"],
    "local": {
        "quiet": [r"diam", r"tenang", r"jangan bicara"],
        "speak": [r"boleh bicara lagi", r"bicara lagi"],
        "there": [r"(?:kamu )?(?:masih )?di sana", r"(?:kamu )?dengar (?:aku|saya)", r"kamu dengar"],
        "repeat": [r"ulangi", r"apa katamu", r"sekali lagi"],
        "go_on": [r"lanjut", r"lanjutkan", r"terus"],
        "files_off": [r"(?:tutup|blokir|matikan) akses (?:ke )?file"],
        "brain": [rf"berpikir dengan {_MODEL}", rf"pakai {_MODEL} untuk berpikir", rf"ganti (?:otakmu|modelmu) ke {_MODEL}"],
        "dictate": [r"(?:catat|aku mau dikte|saya mau dikte)(?: untuk (?P<name>.+))?"],
        "verbatim": [r"baca (?:kata demi kata|apa adanya|lengkap)(?: (?P<name>.+))?"],
        "retry": [r"coba lagi", r"coba sekali lagi"],
        "undo": [r"stop", r"tunggu", r"bukan itu", r"batal"],
        "end": [r"itu saja", r"terima kasih", r"makasih", r"dadah", r"sampai jumpa", r"sudah cukup"],
    },
}
