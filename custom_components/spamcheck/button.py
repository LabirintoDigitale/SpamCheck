"""Pulsante di test dei servizi Piper e Whisper."""

from __future__ import annotations

from homeassistant.components import persistent_notification
from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DEFAULT_HOST_HA,
    DEFAULT_PIPER_PORT,
    DEFAULT_WHISPER_PORT,
    DOMAIN,
    OPT_PIPER_HOST,
    OPT_PIPER_PORT,
    OPT_WHISPER_HOST,
    OPT_WHISPER_PORT,
)
from .wyoming import describe


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([SpamCheckTestButton(hass, entry)])


class SpamCheckTestButton(ButtonEntity):
    """Preme e controlla che Piper e Whisper rispondano."""

    _attr_has_entity_name = True
    _attr_name = "Test Piper e Whisper"
    _attr_icon = "mdi:check-network"

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._hass = hass
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_test_services"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)}, name="SpamCheck"
        )

    async def async_press(self) -> None:
        opts = self._entry.options
        checks = [
            (
                "Piper",
                opts.get(OPT_PIPER_HOST, DEFAULT_HOST_HA),
                int(opts.get(OPT_PIPER_PORT, DEFAULT_PIPER_PORT)),
            ),
            (
                "Whisper",
                opts.get(OPT_WHISPER_HOST, DEFAULT_HOST_HA),
                int(opts.get(OPT_WHISPER_PORT, DEFAULT_WHISPER_PORT)),
            ),
        ]
        lines: list[str] = []
        for label, host, port in checks:
            try:
                await describe(host, port)
                lines.append(f"{label} ({host}:{port}): OK")
            except Exception as err:  # noqa: BLE001
                lines.append(f"{label} ({host}:{port}): ERRORE - {err!r}")
        persistent_notification.async_create(
            self._hass,
            "\n".join(lines),
            title="SpamCheck: test servizi",
            notification_id=f"spamcheck_test_{self._entry.entry_id}",
        )
