"""Sensore con la cronologia delle chiamate passate a SpamCheck."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .history import CallHistory


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([SpamCheckHistorySensor(hass.data[DOMAIN]["history"], entry)])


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
