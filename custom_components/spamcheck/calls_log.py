"""Cronologia delle chiamate ricevute sul centralino, registrata dal dialplan a ogni chiamata in ingresso."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol
from aiohttp import web
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import storage
from homeassistant.util import dt as dt_util

from . import reputation
from .const import DEFAULT_NORMAL_DELAY, DOMAIN, OPT_NORMAL_DELAY, OPT_NORMAL_TO_SPAM
from .contacts import find_name

STORE_KEY = "spamcheck_chiamate"
STORE_VERSION = 1
MAX_CALLS = 500  # le chiamate più vecchie vengono scartate
MAX_RETURNED = 300  # quante ne mostra il pannello


class CallLog:
    """Elenco delle chiamate ricevute, dalla più recente, salvato nello storage di Home Assistant."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.store = storage.Store(hass, STORE_VERSION, STORE_KEY)
        self.calls: list[dict[str, Any]] = []

    async def async_load(self) -> None:
        stored = await self.store.async_load() or {}
        self.calls = stored.get("calls", [])

    async def async_add(self, entry: dict[str, Any]) -> None:
        self.calls.insert(0, entry)
        del self.calls[MAX_CALLS:]
        await self.store.async_save({"calls": self.calls})

    async def async_save(self) -> None:
        await self.store.async_save({"calls": self.calls})


def _no_name(nome: str, numero: str) -> bool:
    """Il nome mandato dal centralino è vuoto o è solo il numero."""
    n = (nome or "").strip()
    return not n or re.sub(r"\D", "", n) == re.sub(r"\D", "", numero or "")


async def _check_spam(hass: HomeAssistant, entry: dict[str, Any], options: dict[str, Any]) -> None:
    """In sottofondo: controllo spam del numero, scritto nella chiamata della lista."""
    rep = reputation.get(hass)
    if rep is None:
        return
    r = await rep.async_check(options, entry["numero"])
    if r is None:
        return
    entry["spam"] = {"livello": r["livello"], "testo": r["testo"], "fonte": r["fonte"]}
    await hass.data[DOMAIN]["call_log"].async_save()


async def webhook_log_call(hass: HomeAssistant, webhook_id: str, request: web.Request) -> web.Response:
    """Riceve dal dialplan una chiamata in ingresso: numero, nome, destinazione."""
    data = request.query
    numero = str(data.get("numero", "")).strip()[:40] or "sconosciuto"
    nome = str(data.get("nome", "")).strip()[:80]
    destinazione = str(data.get("dest", "")).strip()[:40]
    now = dt_util.as_local(dt_util.utcnow())
    entry = {
        "data": now.strftime("%d/%m/%Y"),
        "ora": now.strftime("%H:%M:%S"),
        "numero": numero,
        "nome": nome,
        "destinazione": destinazione,
    }
    await hass.data[DOMAIN]["call_log"].async_add(entry)
    entries = hass.config_entries.async_entries(DOMAIN)
    options = entries[0].options if entries else {}
    # controllo spam solo per i numeri senza nome (né dal centralino né dalla rubrica); il dialplan non aspetta
    if _no_name(nome, numero) and not find_name(hass, numero):
        hass.async_create_background_task(_check_spam(hass, entry, dict(options)), f"spamcheck_rep_{numero}")
    # Risposta per il dialplan: secondi di squillo prima di passare a SpamCheck, o vuoto se disattivato
    if options.get(OPT_NORMAL_TO_SPAM):
        return web.Response(text=str(int(options.get(OPT_NORMAL_DELAY, DEFAULT_NORMAL_DELAY))))
    return web.Response(text="")


def _digits(number: str) -> str:
    """Numero ridotto alle sole cifre locali, così +39 0437 34102 e +39043734102 coincidono."""
    d = re.sub(r"\D", "", number or "")
    if d.startswith("00"):
        d = d[2:]
    if d.startswith("39") and len(d) > 10:
        d = d[2:]
    return d.lstrip("0")


def _phonebook_names(hass: HomeAssistant) -> dict[str, str]:
    """Nomi della rubrica LD Contacts, indicizzati per numero (se l'integrazione c'è)."""
    book = hass.data.get("ld_contacts")
    names: dict[str, str] = {}
    if book is None:
        return names
    for mine in book.contacts.values():
        for contact in mine.values():
            d = contact.get("data", {})
            if d.get("name"):
                name = str(d["name"])
            else:
                name = " ".join(str(x) for x in (d.get("given"), d.get("family")) if x)
            if not name:
                continue
            for phone in d.get("phones", []):
                if isinstance(phone, dict):
                    key = _digits(phone.get("number", ""))
                    if key and key not in names:
                        names[key] = name
    return names


@websocket_api.websocket_command({vol.Required("type"): "spamcheck/calls/list"})
@callback
def ws_list_calls(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Le ultime chiamate ricevute sul centralino, dalla più recente, con il nome dalla rubrica."""
    log: CallLog = hass.data[DOMAIN]["call_log"]
    names = _phonebook_names(hass)
    calls = []
    rep = reputation.get(hass)
    for call in log.calls[:MAX_RETURNED]:
        row = {**call, "rubrica": names.get(_digits(call.get("numero", "")), "")}
        # numero già controllato in un'altra chiamata: si mostra il risultato in memoria
        if "spam" not in row and rep is not None and not row["rubrica"] and _no_name(row.get("nome", ""), row.get("numero", "")):
            hit = rep.cached(row.get("numero", ""))
            if hit:
                row["spam"] = {"livello": hit.get("livello", 0), "testo": hit.get("testo", ""), "fonte": hit.get("fonte", "")}
        calls.append(row)
    connection.send_result(msg["id"], {"calls": calls})
