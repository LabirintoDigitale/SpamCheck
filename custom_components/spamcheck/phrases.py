"""Frasi diverse in base all'interno che ha mandato SPAM:numero (senza dipendenze da Home Assistant)."""

from __future__ import annotations

import re
from typing import Any

from .const import OPT_PHRASES_EXT

MAX_EXTENSIONS = 50


def extension_key(raw: Any) -> str:
    """Interno come si confronta: "SIP/411", '"Casa" <sip:411@host>' e "411" sono lo stesso."""
    text = str(raw or "").strip()
    uri = re.search(r"sips?:([^@>;]+)", text, re.IGNORECASE)
    if uri:
        text = uri.group(1)
    return text.split("@", 1)[0].rsplit("/", 1)[-1].strip().lower()


def clean_phrases(items: Any) -> list[dict[str, str]]:
    """Elenco da salvare: senza righe vuote e con un solo elemento per interno (vale il primo)."""
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        ext = str(item.get("ext") or "").strip()[:80]
        key = extension_key(ext)
        phrase_1 = str(item.get("phrase_1") or "").strip()
        phrase_2 = str(item.get("phrase_2") or "").strip()
        if not key or key in seen or not (phrase_1 or phrase_2):
            continue
        seen.add(key)
        result.append({"ext": ext, "phrase_1": phrase_1, "phrase_2": phrase_2})
    return result[:MAX_EXTENSIONS]


def phrases_for(options: Any, sender: str) -> tuple[str, str]:
    """(frase 1, frase 2) proprie dell'interno; vuote se non ci sono: allora valgono quelle generali."""
    key = extension_key(sender)
    if key:
        for item in clean_phrases(options.get(OPT_PHRASES_EXT)):
            if extension_key(item["ext"]) == key:
                return item["phrase_1"], item["phrase_2"]
    return "", ""
