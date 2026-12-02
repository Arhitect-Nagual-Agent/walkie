"""Keys hidden by their value, and mail addresses taken out — before anything is said.

What walkie says goes to ElevenLabs. A session's chat, the senior's answer or a file the brain read may hold a key; a
list of the files that hold keys is never whole, so the value itself is looked at: the providers' key shapes, private
key blocks, the values of names that say «key», «token», «secret», «password», and long strings that look random. The
mail address of your Claude account is in the brain's own context (Claude Code puts it there): it is never said either.
"""
from __future__ import annotations

import re

HIDDEN = "‹key hidden›"
# the providers' own shapes, the most particular first (a JWT before a long base64 string)
SHAPES = [re.compile(p) for p in (
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----(?:[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----|[\s\S]*)",
    r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}",
    r"\bsk-(?:proj-|svcacct-|admin-|ant-[a-z0-9]+-)?[A-Za-z0-9_-]{20,}",
    r"\bsk_[A-Za-z0-9]{32,}",
    r"\bAIza[0-9A-Za-z_-]{35}",
    r"\bgsk_[A-Za-z0-9]{40,}",
    r"\bnvapi-[A-Za-z0-9_-]{40,}",
    r"\bgithub_pat_[A-Za-z0-9_]{60,}",
    r"\bgh[pousr]_[A-Za-z0-9]{36,}",
    r"\bxox[abposr]-[A-Za-z0-9-]{10,}",
    r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",
    r"\bya29\.[0-9A-Za-z_-]{20,}",
    r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b",
)]
BEARER = re.compile(r"(?i)\b(Bearer|Basic|Token)\s+(?!‹)([A-Za-z0-9._~+/=-]{12,})")
# the password inside an address: postgres://app:<password>@db
IN_ADDRESS = re.compile(r"(?i)(\b[a-z][a-z0-9+.-]*://[^\s:/@]+:)(?!‹)([^\s@/]+)(?=@)")
# «NAME=value», «"name": "value"», «name: value» — when the name says it is a secret. The value ends at a space, a
# quote or «,;}», and at «&» only where an address's next parameter starts («?token=…&page=2»): «&» is a common sign
# in a made-up password
NAMED = re.compile(r"(?i)(\b[\w.-]*(?:key|token|secret|pass(?:w(?:or)?d)?|pwd|auth|cookie|credential|session)[\w.-]*"
                   r"[\"']?\s*[:=]\s*[\"']?)(?!‹)(?!(?:Bearer|Basic|Token)\b)([^\s\"',;}]+?)(?=&\w+=|[\s\"',;}]|$)")
# the same in Russian («пароль: котик2020», «ключ API = …»), the other language walkie's gates understand
NAMED_RU = re.compile(r"(?i)(\b(?:пароль|пароля|ключ|ключа|токен|токена|секрет|пин-?код)\b[\w ]{0,12}?"
                      r"\s*[:=]\s*[\"']?)(?!‹)([^\s\"',;]+)")
# long strings with the look of a random one: hex, base64 — with digits and letters, base64 in both cases
HEX = re.compile(r"\b(?=[0-9a-fA-F]*\d)(?=[0-9a-fA-F]*[a-fA-F])[0-9a-fA-F]{32,}\b")
BASE64 = re.compile(r"(?<![A-Za-z0-9+/])(?=[A-Za-z0-9+/]*\d)(?=[A-Za-z0-9+/]*[a-z])(?=[A-Za-z0-9+/]*[A-Z])"
                    r"[A-Za-z0-9+/]{40,}={0,2}")
# a mail address: a name, «@», a host with a dot in it («user@localhost» and a lone «@» are not one)
MAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+(?![\w-])")
NO_MAIL = "an email address"


def redact(text: str) -> tuple[str, int]:
    """``text`` with every key in it hidden, and how many were."""
    if not text:
        return text, 0
    count = 0

    def hide(match: re.Match) -> str:
        nonlocal count
        count += 1
        return HIDDEN

    for shape in SHAPES:
        text = shape.sub(hide, text)
    text = BEARER.sub(lambda m: f"{m.group(1)} {hide(m)}", text)
    text = IN_ADDRESS.sub(lambda m: m.group(1) + hide(m), text)
    text = NAMED.sub(lambda m: m.group(0) if _harmless(m.group(2)) else m.group(1) + hide(m), text)
    text = NAMED_RU.sub(lambda m: m.group(0) if _harmless(m.group(2)) else m.group(1) + hide(m), text)
    text = HEX.sub(hide, text)
    text = BASE64.sub(hide, text)
    return text, count


def no_mail(text: str) -> str:
    """``text`` with every mail address taken out."""
    if not text or "@" not in text:
        return text
    return MAIL.sub(NO_MAIL, text)


def _harmless(value: str) -> bool:
    """A named value that is no secret: a plain number («MAX_TOKENS = 4096»), or a word of speech — «Auth: added
    login», «session: Docs» are what sessions write every day. A secret is long, or has a digit or a sign in it."""
    value = value.rstrip(".!?:)")  # a sentence's end is no part of it
    if value.isdigit():
        return len(value) < 12
    return len(value) < 8 or (value.isalpha() and len(value) < 16)
