"""Nome sul display e suoneria dei telefoni mentre squillano.

Prima del Dial il dialplan chiede al webhook "nome|Alert-Info":
- nome: dalla rubrica LD Contacts; se non c'è, l'esito del controllo spam (tellows o
  IPQualityScore); vuoto se il centralino manda già un nome o se non c'è risposta in tempo;
- Alert-Info: la suoneria scelta nelle impostazioni per i numeri spam o sospetti.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

from homeassistant.core import HomeAssistant

from . import reputation
from .calls_log import _no_name
from .const import OPT_ALERT_SPAM, OPT_ALERT_SUSPECT, OPT_DISPLAY_NAME
from .contacts import find_name

# Quanto il telefono può aspettare il controllo spam prima di squillare
DISPLAY_WAIT_SECONDS = 2.5
MAX_NAME = 40


def _clean_name(text: str) -> str:
    """Senza i caratteri che rompono il dialplan (virgola, |, virgolette, a capo)."""
    return " ".join(re.sub(r'[,|"\r\n;]+', " ", text or "").split())[:MAX_NAME]


def _clean_alert(text: str) -> str:
    return re.sub(r"[,|\r\n]+", "", text or "").strip()[:200]


async def display_info(
    hass: HomeAssistant, options: dict[str, Any], caller: str, nome: str
) -> tuple[str, str]:
    """(nome da mostrare, Alert-Info); stringhe vuote = lascia com'è."""
    if not options.get(OPT_DISPLAY_NAME, True):
        return "", ""
    name = find_name(hass, caller)
    if name:
        return _clean_name(name), ""
    if not _no_name(nome, caller):
        return "", ""  # il centralino manda già un nome
    rep = reputation.get(hass)
    if rep is None:
        return "", ""
    try:
        r = await asyncio.wait_for(rep.async_check(options, caller), DISPLAY_WAIT_SECONDS)
    except TimeoutError:
        r = None  # il controllo continua in sottofondo e resta in memoria per la prossima volta
    if not r:
        return "", ""
    level = r.get("livello", reputation.level_of(r))
    alert = {2: options.get(OPT_ALERT_SPAM, ""), 1: options.get(OPT_ALERT_SUSPECT, "")}.get(level, "")
    return _clean_name(reputation.display_of(r)), _clean_alert(alert)
