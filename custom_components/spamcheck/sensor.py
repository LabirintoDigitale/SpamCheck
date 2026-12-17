"""Sensore con la cronologia delle chiamate passate a SpamCheck."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .contacts import find_name
from .history import CallHistory


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    history: CallHistory = hass.data[DOMAIN]["history"]
    async_add_entities([SpamCheckHistorySensor(history, entry)])
    known: set[str] = set()

    @callback
    def _sync_numbers() -> None:
        """Crea un'entità per ogni nuovo numero che ha chiamato."""
        new = [number for number in history.numbers() if number not in known]
        if new:
            known.update(new)
            async_add_entities([SpamCheckNumberSensor(history, entry, n) for n in new])

    _sync_numbers()  # numeri già presenti dopo il riavvio
    entry.async_on_unload(history.async_listen(_sync_numbers))


class SpamCheckHistorySensor(SensorEntity):
    """Numero di chiamate; gli attributi elencano data, ora, numero e messaggio."""

    _attr_has_entity_name = True
    _attr_name = "Cronologia chiamate"
    _attr_icon = "mdi:format-list-bulleted"

    def __init__(self, history: CallHistory, entry: ConfigEntry) -> None:
        self._history = history
        self._attr_unique_id = f"{entry.entry_id}_cronologia"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)}, name="SpamCheck"
        )

    @property
    def native_value(self) -> int:
        return self._history.count()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "numero_selezionato": self._history.selected,
            "chiamate": self._history.shown(),
        }

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._history.async_listen(self.async_write_ha_state))


class SpamCheckNumberSensor(SensorEntity):
    """Un'entità per ogni numero: numero di chiamate e lista con data, ora e messaggio."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:phone-log"

    def __init__(self, history: CallHistory, entry: ConfigEntry, number: str) -> None:
        self._history = history
        self._number = number
        self._attr_unique_id = f"{entry.entry_id}_numero_{number}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)}, name="SpamCheck"
        )

    @property
    def name(self) -> str:
        """Nome dalla rubrica se il numero è in rubrica, altrimenti il numero."""
        return self._contact_name() or self._number

    def _contact_name(self) -> str | None:
        return find_name(self.hass, self._number) if self.hass else None

    @property
    def native_value(self) -> int:
        return self._history.count_for(self._number)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        calls = self._history.entries_for(self._number)
        return {
            "numero": self._number,
            "nome": self._contact_name() or "",
            "ultimo_messaggio": calls[0]["messaggio"] if calls else "",
            "chiamate": calls,
        }

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._history.async_listen(self.async_write_ha_state))
