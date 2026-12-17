"""Selettore del numero: sceglie di quale numero vedere la cronologia."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .history import ALL_NUMBERS, CallHistory


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([SpamCheckNumberSelect(hass.data[DOMAIN]["history"], entry)])


class SpamCheckNumberSelect(SelectEntity):
    """Numero di cui mostrare la cronologia (o tutti)."""

    _attr_has_entity_name = True
    _attr_name = "Cronologia: numero"
    _attr_icon = "mdi:phone-log"

    def __init__(self, history: CallHistory, entry: ConfigEntry) -> None:
        self._history = history
        self._attr_unique_id = f"{entry.entry_id}_cronologia_numero"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)}, name="SpamCheck"
        )

    @property
    def options(self) -> list[str]:
        return [ALL_NUMBERS, *self._history.numbers()]

    @property
    def current_option(self) -> str:
        return self._history.selected if self._history.selected in self.options else ALL_NUMBERS

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._history.async_listen(self.async_write_ha_state))

    async def async_select_option(self, option: str) -> None:
        self._history.select(option)
