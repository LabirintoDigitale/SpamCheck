"""Cronologia delle chiamate ricevute sul centralino, registrata dal dialplan a ogni chiamata in ingresso."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from aiohttp import web
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import storage
from homeassistant.util import dt as dt_util

from .const import DEFAULT_NORMAL_DELAY, DOMAIN, OPT_NORMAL_DELAY, OPT_NORMAL_TO_SPAM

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
    # Risposta per il dialplan: secondi di squillo prima di passare a SpamCheck, o vuoto se disattivato
    entries = hass.config_entries.async_entries(DOMAIN)
    options = entries[0].options if entries else {}
    if options.get(OPT_NORMAL_TO_SPAM):
        return web.Response(text=str(int(options.get(OPT_NORMAL_DELAY, DEFAULT_NORMAL_DELAY))))
    return web.Response(text="")


@websocket_api.websocket_command({vol.Required("type"): "spamcheck/calls/list"})
@callback
def ws_list_calls(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Le ultime chiamate ricevute sul centralino, dalla più recente."""
    log: CallLog = hass.data[DOMAIN]["call_log"]
    connection.send_result(msg["id"], {"calls": log.calls[:MAX_RETURNED]})
