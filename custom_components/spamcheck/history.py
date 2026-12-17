"""Cronologia delle chiamate passate a SpamCheck: numero, data, ora e messaggio tradotto."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

STORAGE_VERSION = 1
STORAGE_KEY = "spamcheck_history"
# Tutte le chiamate restano salvate, ma lo stato ne mostra solo le ultime:
# uno stato di Home Assistant ha un limite di dimensione per gli attributi.
MAX_ENTRIES = 500
SHOWN_ENTRIES = 20
ALL_NUMBERS = "tutti"


class CallHistory:
    """Registro persistente delle chiamate gestite da SpamCheck."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._entries: list[dict[str, Any]] = []
        self._listeners: list[Callable[[], None]] = []
        self.selected: str = ALL_NUMBERS

    async def async_load(self) -> None:
        data = await self._store.async_load()
        if data and isinstance(data.get("entries"), list):
            self._entries = data["entries"]

    async def async_add(self, caller: str, text: str) -> None:
        now = dt_util.as_local(dt_util.utcnow())
        self._entries.append(
            {
                "numero": caller or "sconosciuto",
                "data": now.strftime("%d/%m/%Y"),
                "ora": now.strftime("%H:%M:%S"),
                "messaggio": text or "(nessun testo riconosciuto)",
            }
        )
        del self._entries[:-MAX_ENTRIES]
        await self._store.async_save({"entries": self._entries})
        self._notify()

    def count(self) -> int:
        return len(self._entries)

    def numbers(self) -> list[str]:
        """Numeri distinti, nell'ordine della prima chiamata."""
        seen: list[str] = []
        for entry in self._entries:
            if entry["numero"] not in seen:
                seen.append(entry["numero"])
        return seen

    def shown(self) -> list[dict[str, Any]]:
        """Ultime chiamate del numero selezionato (o di tutti), più recenti per prime."""
        entries = (
            self._entries
            if self.selected == ALL_NUMBERS
            else [e for e in self._entries if e["numero"] == self.selected]
        )
        return list(reversed(entries))[:SHOWN_ENTRIES]

    def count_for(self, number: str) -> int:
        return sum(1 for e in self._entries if e["numero"] == number)

    def entries_for(self, number: str) -> list[dict[str, Any]]:
        """Ultime chiamate di un numero, più recenti per prime."""
        matches = [e for e in self._entries if e["numero"] == number]
        return list(reversed(matches))[:SHOWN_ENTRIES]

    def select(self, option: str) -> None:
        self.selected = option
        self._notify()

    def async_listen(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()
