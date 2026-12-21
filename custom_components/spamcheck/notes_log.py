"""Registro di Notes: tutte le frasi trascritte da Whisper per ogni numero in lista."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import storage
from homeassistant.util import dt as dt_util

from .calls_log import _digits, _phonebook_names
from .const import DOMAIN

STORE_KEY = "spamcheck_notes"
STORE_VERSION = 1
MAX_NOTES = 2000  # le note più vecchie vengono scartate
NOTES_KEY = "notes_log"


class NotesLog:
    """Note ricevute, dalla più recente, salvate nello storage di Home Assistant."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.store = storage.Store(hass, STORE_VERSION, STORE_KEY)
        self.notes: list[dict[str, Any]] = []

    async def async_load(self) -> None:
        stored = await self.store.async_load() or {}
        self.notes = stored.get("notes", [])

    async def async_add(self, caller: str, text: str) -> None:
        now = dt_util.as_local(dt_util.utcnow())
        self.notes.insert(
            0,
            {
                "numero": caller or "sconosciuto",
                "data": now.strftime("%d/%m/%Y"),
                "ora": now.strftime("%H:%M:%S"),
                "testo": text or "(nessun testo riconosciuto)",
            },
        )
        del self.notes[MAX_NOTES:]
        await self.store.async_save({"notes": self.notes})

    def by_number(self, names: dict[str, str]) -> list[dict[str, Any]]:
        """Note raggruppate per numero; numeri ordinati per nota più recente."""
        groups: dict[str, dict[str, Any]] = {}
        for note in self.notes:  # già dalla più recente
            key = _digits(note["numero"]) or note["numero"]
            group = groups.get(key)
            if group is None:
                group = groups[key] = {
                    "numero": note["numero"],
                    "rubrica": names.get(key, ""),
                    "note": [],
                }
            group["note"].append({"data": note["data"], "ora": note["ora"], "testo": note["testo"]})
        return list(groups.values())


@websocket_api.websocket_command({vol.Required("type"): "spamcheck/notes/list"})
@callback
def ws_list_notes(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Tutte le note per numero, con il nome dalla rubrica."""
    log: NotesLog | None = hass.data.get(DOMAIN, {}).get(NOTES_KEY)
    numbers = log.by_number(_phonebook_names(hass)) if log else []
    connection.send_result(msg["id"], {"numeri": numbers})
