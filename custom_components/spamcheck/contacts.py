"""Nome dalla rubrica di LD Contacts (app NaviSIP), dato un numero di telefono.

SpamCheck non dipende da LD Contacts: se la sua integrazione non c'è o non ha contatti,
il nome non si trova e si mostra il numero come prima.
"""

from __future__ import annotations

import re
from typing import Any

from homeassistant.core import HomeAssistant

LD_CONTACTS_DOMAIN = "ld_contacts"
# sotto questa lunghezza un numero è troppo corto per confrontarlo con sicurezza
MIN_DIGITS = 6
# quanti numeri finali confrontare quando i prefissi internazionali non coincidono
TAIL_DIGITS = 9


def normalize(number: str) -> str:
    """Solo cifre, senza 00 o prefisso italiano +39: «+39 333 123 4567» → «3331234567»."""
    digits = re.sub(r"\D", "", number or "")
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("39") and len(digits) > 10:
        digits = digits[2:]
    return digits


def _same_number(a: str, b: str) -> bool:
    if a == b:
        return True
    if len(a) >= TAIL_DIGITS and len(b) >= TAIL_DIGITS:
        return a[-TAIL_DIGITS:] == b[-TAIL_DIGITS:]
    return False


def _contact_name(d: dict[str, Any]) -> str:
    if d.get("name"):
        return str(d["name"])
    return " ".join(str(p) for p in (d.get("given"), d.get("family")) if p)


def find_name(hass: HomeAssistant, number: str) -> str | None:
    """Il nome del contatto che ha questo numero, oppure None."""
    target = normalize(number)
    if len(target) < MIN_DIGITS:
        return None

    ld = hass.data.get(LD_CONTACTS_DOMAIN)
    contacts = getattr(ld, "contacts", None)
    if not isinstance(contacts, dict):
        return None

    # una rubrica per ogni utente di Home Assistant: si cerca in tutte
    for mine in contacts.values():
        if not isinstance(mine, dict):
            continue
        for contact in mine.values():
            d = contact.get("data", {}) if isinstance(contact, dict) else {}
            for phone in d.get("phones", []):
                if not isinstance(phone, dict):
                    continue
                if _same_number(normalize(str(phone.get("number", ""))), target):
                    return _contact_name(d) or None
    return None
