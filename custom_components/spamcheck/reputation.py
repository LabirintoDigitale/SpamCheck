"""Controllo spam dei numeri che chiamano il centralino: tellows o IPQualityScore.

Si controllano solo i numeri veri (almeno 6 cifre) che non sono nella rubrica LD Contacts e non hanno un
nome dal centralino. Il risultato resta in memoria per 30 giorni, così lo stesso numero non consuma altri
controlli, e c'è un contatore dei controlli fatti nel mese (i piani dei servizi hanno un limite mensile).
Il controllo gira in sottofondo: il dialplan non aspetta.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any
from urllib.parse import quote

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers import storage
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    DOMAIN,
    OPT_IPQS_KEY,
    OPT_REP_PROVIDER,
    OPT_TELLOWS_KEY,
    OPT_TELLOWS_PARTNER,
    REP_IPQS,
    REP_OFF,
    REP_TELLOWS,
)

_LOGGER = logging.getLogger(__name__)

STORE_KEY = "spamcheck_reputazione"
STORE_VERSION = 1
KEEP_SECONDS = 30 * 24 * 3600
MAX_CACHE = 2000
MIN_DIGITS = 6
TIMEOUT = aiohttp.ClientTimeout(total=8)
REP_KEY = "reputation"


def _type_group(kind: str) -> str | None:
    """Gruppo del tipo di chiamante tellows (None se neutro o positivo, es. «Affidabile»)."""
    t = (kind or "").lower()
    if not t:
        return None
    groups = (
        ("truffa", ("truff", "fraud", "scam", "phishing", "frode", "raggiro")),
        ("crediti", ("recupero", "credit", "debt", "incass", "inkasso")),
        ("sondaggio", ("sondagg", "survey", "umfrage", "ricerca di mercato")),
        ("telemarketing", ("telemarketing", "vendit", "pubblicit", "sales", "commercial", "werbung", "promo")),
        ("muta", ("muta", "silent", "ping", "squillo", "riattacca")),
        ("spam", ("spam", "molest", "aggressiv")),
    )
    for group, words in groups:
        if any(w in t for w in words):
            return group
    return None


def digits_key(number: str) -> str:
    """Chiave della memoria: sole cifre, senza 00 / +39 davanti."""
    d = re.sub(r"\D", "", number or "")
    if d.startswith("00"):
        d = d[2:]
    if d.startswith("39") and len(d) > 10:
        d = d[2:]
    return d


def _e164(number: str) -> str:
    """Il numero in formato internazionale (+39 se è italiano senza prefisso)."""
    n = (number or "").strip()
    d = re.sub(r"\D", "", n)
    if n.startswith("+"):
        return "+" + d
    if d.startswith("00"):
        return "+" + d[2:]
    return "+39" + d


def _tellows_number(number: str) -> str:
    """Il numero come lo vuole tellows.it: nazionale per l'Italia, 00 davanti per l'estero."""
    e = _e164(number)
    if e.startswith("+39"):
        return e[3:]
    return "00" + e[1:]


def _tag(xml: str, name: str) -> str:
    m = re.search(rf"(?is)<{name}>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</{name}>", xml)
    return m.group(1).strip() if m else ""


def level_of(r: dict[str, Any]) -> int:
    """2 = pericoloso, 1 = sospetto, 0 = niente di male."""
    if r.get("fonte") == REP_TELLOWS:
        score = int(r.get("punteggio", 0))
        group = _type_group(r.get("tipo", ""))
        if score >= 8 or group == "truffa":
            return 2
        if score >= 7 or group is not None:
            return 1
        return 0
    score = int(r.get("rischio", 0))
    if r.get("spammer") or score >= 90:
        return 2
    if r.get("sospetto") or score >= 85:
        return 1
    return 0


def summary_of(r: dict[str, Any]) -> str:
    """In breve, per la lista delle chiamate."""
    lvl = level_of(r)
    parts: list[str] = []
    if r.get("fonte") == REP_TELLOWS:
        kind = r.get("tipo", "")
        ratings = int(r.get("valutazioni", 0))
        if kind and lvl > 0:
            parts.append(f"⚠ {kind}")
        elif kind:
            parts.append(kind)
        elif lvl > 0:
            parts.append("⚠ Sospetto")
        else:
            parts.append("✓ Nessuna segnalazione" if ratings == 0 else "✓ Nessun problema")
        parts.append(f"tellows {r.get('punteggio', 0)}/9")
        if ratings:
            parts.append(f"{ratings} valutazion{'e' if ratings == 1 else 'i'}")
        if r.get("luogo"):
            parts.append(str(r["luogo"]))
        return " · ".join(parts)
    score = int(r.get("rischio", 0))
    if r.get("spammer"):
        parts.append("⚠ Spam segnalato")
    elif score >= 90:
        parts.append("⚠ Rischio alto")
    elif lvl > 0:
        parts.append("⚠ Sospetto")
    else:
        parts.append("✓ Nessuna segnalazione")
    parts.append(f"rischio {score}")
    line = {"wireless": "cellulare", "landline": "fisso", "voip": "VoIP", "toll-free": "numero verde",
            "premium rate": "a pagamento"}.get(str(r.get("linea", "")).lower(), "")
    if line:
        parts.append(line)
    if r.get("operatore") and r.get("operatore") != "N/A":
        parts.append(str(r["operatore"]))
    return " · ".join(parts)


def display_of(r: dict[str, Any]) -> str:
    """Testo breve per il display del telefono (solo caratteri semplici)."""
    lvl = level_of(r)
    label = ("OK", "Sospetto", "SPAM")[lvl]
    if r.get("fonte") == REP_TELLOWS:
        text = f"{label} {r.get('punteggio', 0)}/9"
        kind = str(r.get("tipo", ""))
        if kind and lvl > 0:
            text += f" {kind}"
    else:
        text = f"{label} rischio {int(r.get('rischio', 0))}"
    return text


class Reputation:
    """Memoria dei risultati e contatore mensile, nello storage di Home Assistant."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.store = storage.Store(hass, STORE_VERSION, STORE_KEY)
        self.cache: dict[str, dict[str, Any]] = {}
        self.month = ""
        self.used = 0
        self.last_error = ""
        # controlli in corso: chi chiede lo stesso numero aspetta lo stesso controllo
        self._tasks: dict[str, asyncio.Task] = {}

    async def async_load(self) -> None:
        stored = await self.store.async_load() or {}
        self.cache = stored.get("cache", {})
        self.month = stored.get("month", "")
        self.used = int(stored.get("used", 0))

    async def _save(self) -> None:
        if len(self.cache) > MAX_CACHE:
            for key in sorted(self.cache, key=lambda k: self.cache[k].get("ora", 0))[: len(self.cache) - MAX_CACHE]:
                del self.cache[key]
        await self.store.async_save({"cache": self.cache, "month": self.month, "used": self.used})

    def used_this_month(self) -> int:
        return self.used if self.month == time.strftime("%Y%m") else 0

    def cached(self, number: str) -> dict[str, Any] | None:
        r = self.cache.get(digits_key(number))
        if r and time.time() - r.get("ora", 0) < KEEP_SECONDS:
            return r
        return None

    def clear(self) -> None:
        self.cache = {}

    async def async_check(self, options: dict[str, Any], number: str) -> dict[str, Any] | None:
        """Controlla il numero (dalla memoria se c'è già). None se il servizio è spento o non risponde."""
        provider = options.get(OPT_REP_PROVIDER, REP_OFF)
        key = digits_key(number)
        if provider not in (REP_IPQS, REP_TELLOWS) or len(key) < MIN_DIGITS:
            return None
        hit = self.cached(number)
        if hit and hit.get("fonte") == provider:
            return hit
        task = self._tasks.get(key)
        if task is None:
            task = self.hass.async_create_task(self._lookup(provider, options, number, key))
            self._tasks[key] = task
            task.add_done_callback(lambda _t, k=key: self._tasks.pop(k, None))
        # shield: chi smette di aspettare (timeout del display) non annulla il controllo
        return await asyncio.shield(task)

    async def _lookup(
        self, provider: str, options: dict[str, Any], number: str, key: str
    ) -> dict[str, Any] | None:
        if provider == REP_TELLOWS:
            r = await self._tellows(options, number)
        else:
            r = await self._ipqs(options, number)
        if r is None:
            return None
        r["ora"] = int(time.time())
        r["livello"] = level_of(r)
        r["testo"] = summary_of(r)
        self.cache[key] = r
        await self._save()
        return r

    def _count(self) -> None:
        month = time.strftime("%Y%m")
        if self.month != month:
            self.month = month
            self.used = 0
        self.used += 1

    async def _get(self, url: str) -> tuple[int, str]:
        session = async_get_clientsession(self.hass)
        async with session.get(url, timeout=TIMEOUT, headers={"User-Agent": "SpamCheck"}) as resp:
            return resp.status, await resp.text()

    async def _ipqs(self, options: dict[str, Any], number: str) -> dict[str, Any] | None:
        api_key = str(options.get(OPT_IPQS_KEY, "")).strip()
        if not api_key:
            self.last_error = "manca la chiave IPQualityScore"
            return None
        url = (f"https://ipqualityscore.com/api/json/phone/{quote(api_key, safe='')}/"
               f"{quote(_e164(number), safe='')}?country%5B%5D=IT")
        try:
            status, text = await self._get(url)
            self._count()
            data = json.loads(text)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            self.last_error = f"IPQualityScore non raggiungibile ({type(err).__name__})"
            _LOGGER.warning("SpamCheck: %s", self.last_error)
            return None
        if not data.get("success"):
            self.last_error = str(data.get("message") or f"risposta non valida (HTTP {status})")[:200]
            _LOGGER.warning("SpamCheck: controllo spam: %s", self.last_error)
            return None
        self.last_error = ""
        return {
            "fonte": REP_IPQS,
            "rischio": int(data.get("fraud_score", 0)),
            "spammer": bool(data.get("spammer")),
            "sospetto": bool(data.get("risky") or data.get("recent_abuse")),
            "linea": str(data.get("line_type", "")),
            "operatore": str(data.get("carrier", "")),
        }

    async def _tellows(self, options: dict[str, Any], number: str) -> dict[str, Any] | None:
        partner = str(options.get(OPT_TELLOWS_PARTNER, "")).strip()
        api_key = str(options.get(OPT_TELLOWS_KEY, "")).strip()
        if not partner or not api_key:
            self.last_error = "mancano partner e chiave tellows"
            return None
        url = (f"https://www.tellows.it/basic/num/{quote(_tellows_number(number), safe='')}"
               f"?xml=1&partner={quote(partner, safe='')}&apikey={quote(api_key, safe='')}")
        try:
            status, text = await self._get(url)
            self._count()
        except (aiohttp.ClientError, TimeoutError) as err:
            self.last_error = f"tellows non raggiungibile ({type(err).__name__})"
            _LOGGER.warning("SpamCheck: %s", self.last_error)
            return None
        score_txt = _tag(text, "score")
        if not score_txt.isdigit():
            msg = _tag(text, "error") or _tag(text, "message") or f"risposta senza punteggio (HTTP {status})"
            self.last_error = msg[:200]
            _LOGGER.warning("SpamCheck: controllo spam tellows: %s", self.last_error)
            return None
        types = _tag(text, "callerTypes")
        kind = _tag(types, "name") or _tag(types, "caller")
        comments = _tag(text, "comments")
        self.last_error = ""
        return {
            "fonte": REP_TELLOWS,
            "punteggio": max(1, min(9, int(score_txt))),
            "tipo": kind,
            "valutazioni": int(comments) if comments.isdigit() else 0,
            "luogo": _tag(text, "location"),
        }


def get(hass: HomeAssistant) -> Reputation | None:
    return hass.data.get(DOMAIN, {}).get(REP_KEY)
