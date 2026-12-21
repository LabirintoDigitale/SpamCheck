"""JAIL: numeri bloccati. Il dialplan chiede a ogni chiamata se il numero è in lista e cosa fare."""

from __future__ import annotations

import re
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .calls_log import _digits
from .const import DEFAULT_JAIL_ACTION, JAIL_REJECT, JAIL_SPAM, OPT_JAIL_ACTION, OPT_JAIL_NUMBERS


def _split(raw: str | None) -> list[str]:
    """Voci della lista, separate da virgola, punto e virgola o a capo (spazi ammessi nel numero)."""
    return [p.strip() for p in re.split(r"[,;\n]+", raw or "") if p.strip()]


def jail_numbers(raw: str | None) -> set[str]:
    """Numeri bloccati, ridotti alle cifre locali."""
    return {d for d in (_digits(p) for p in _split(raw)) if d}


def jail_action(options: dict[str, Any], caller: str) -> str:
    """Cosa fare con una chiamata: "reject", "spam", oppure "" se il numero non è bloccato."""
    number = _digits(caller)
    if not number or number not in jail_numbers(options.get(OPT_JAIL_NUMBERS, "")):
        return ""
    action = options.get(OPT_JAIL_ACTION, DEFAULT_JAIL_ACTION)
    return action if action in (JAIL_REJECT, JAIL_SPAM) else DEFAULT_JAIL_ACTION


def update_jail(hass: HomeAssistant, entry: ConfigEntry, number: str, add: bool) -> bool:
    """Aggiunge o toglie un numero dalla lista (messaggi JAIL:numero e UNJAIL:numero)."""
    key = _digits(number)
    if not key:
        return False
    items = _split(entry.options.get(OPT_JAIL_NUMBERS, ""))
    present = any(_digits(p) == key for p in items)
    if add == present:
        return False  # già in lista, o già assente
    if add:
        items.append(number.strip())
    else:
        items = [p for p in items if _digits(p) != key]
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, OPT_JAIL_NUMBERS: ", ".join(items)}
    )
    return True
