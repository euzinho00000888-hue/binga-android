"""Limpeza de texto (balao e fala) e normalizacao pra comandos locais."""
from __future__ import annotations

import re
import unicodedata

_URL = re.compile(r"https?://\S+")
_MD = re.compile(r"[*_#`~>|]")
_WS = re.compile(r"\s+")


def clean(s: str | None) -> str:
    if not s:
        return ""
    s = _URL.sub("", s)
    s = _MD.sub("", s)
    return _WS.sub(" ", s).strip()


def for_speech(s: str | None) -> str:
    """Igual ao clean(), mas tambem tira emojis/simbolos que o sintetizador le errado."""
    s = clean(s)
    out = []
    for ch in s:
        cp = ord(ch)
        if cp >= 0x10000:                 # emojis (fora do plano basico)
            continue
        if 0x2600 <= cp <= 0x27BF:        # simbolos diversos / dingbats
            continue
        if cp in (0x200D, 0xFE0F):        # juntador / seletor de variacao
            continue
        if unicodedata.category(ch) == "So":
            continue
        out.append(ch)
    return _WS.sub(" ", "".join(out)).strip()


def norm(s: str) -> str:
    """minusculas, sem acentos."""
    n = unicodedata.normalize("NFD", s.lower())
    n = "".join(c for c in n if unicodedata.category(c) != "Mn")
    return n.strip()
