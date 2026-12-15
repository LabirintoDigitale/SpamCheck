"""Integrazione SpamCheck: gestione delle chiamate inoltrate tramite Asterisk ARI."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp
import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError

from .ari_client import AriClient, AriError
from .const import (
    CONF_APP_NAME,
    CONF_AUTO_ANSWER,
    CONF_AUTO_HANGUP_DELAY,
    CONF_AUTO_MEDIA,
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_USE_SSL,
    CONF_USERNAME,
    DEFAULT_APP_NAME,
    DEFAULT_AUTO_HANGUP_DELAY,
    DOMAIN,
    EVENT_CALL,
    SERVICE_ANSWER,
    SERVICE_HANGUP,
    SERVICE_PLAY,
)

_LOGGER = logging.getLogger(__name__)

SERVICE_CHANNEL_SCHEMA = vol.Schema({vol.Required("channel_id"): str})
SERVICE_PLAY_SCHEMA = vol.Schema(
    {vol.Required("channel_id"): str, vol.Required("media"): str}
)


def _clients(hass: HomeAssistant) -> list[AriClient]:
    return list(hass.data.get(DOMAIN, {}).values())


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    """Registra i servizi una sola volta."""

    async def _answer(call: ServiceCall) -> None:
        await _first_client(hass).answer(call.data["channel_id"])

    async def _hangup(call: ServiceCall) -> None:
        await _first_client(hass).hangup(call.data["channel_id"])

    async def _play(call: ServiceCall) -> None:
        await _first_client(hass).play(call.data["channel_id"], call.data["media"])

    hass.services.async_register(DOMAIN, SERVICE_ANSWER, _answer, SERVICE_CHANNEL_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_HANGUP, _hangup, SERVICE_CHANNEL_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_PLAY, _play, SERVICE_PLAY_SCHEMA)
    return True


def _first_client(hass: HomeAssistant) -> AriClient:
    clients = _clients(hass)
    if not clients:
        raise HomeAssistantError("SpamCheck non è configurato")
    return clients[0]


async def _auto_answer(hass: HomeAssistant, entry: ConfigEntry, channel_id: str) -> None:
    """Risponde alla chiamata, riproduce l'audio opzionale e la chiude dopo il ritardo."""
    client = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if client is None:
        return
    options = entry.options
    try:
        await client.answer(channel_id)
        media = options.get(CONF_AUTO_MEDIA, "")
        if media:
            await client.play(channel_id, media)
        await asyncio.sleep(
            options.get(CONF_AUTO_HANGUP_DELAY, DEFAULT_AUTO_HANGUP_DELAY)
        )
        await client.hangup(channel_id)
    except asyncio.CancelledError:
        raise
    except (AriError, aiohttp.ClientError, asyncio.TimeoutError) as err:
        # La chiamata può essere già terminata dal chiamante
        _LOGGER.info("SpamCheck: risposta automatica su %s non completata: %s", channel_id, err)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Avvia il client ARI per questa configurazione."""

    async def _on_call(payload: dict[str, Any]) -> None:
        hass.bus.async_fire(EVENT_CALL, payload)
        if entry.options.get(CONF_AUTO_ANSWER):
            hass.async_create_background_task(
                _auto_answer(hass, entry, payload["channel_id"]),
                f"spamcheck_auto_answer_{payload['channel_id']}",
            )

    data = entry.data
    client = AriClient(
        hass,
        host=data[CONF_HOST],
        port=data[CONF_PORT],
        username=data[CONF_USERNAME],
        password=data[CONF_PASSWORD],
        use_ssl=data.get(CONF_USE_SSL, False),
        app_name=data.get(CONF_APP_NAME, DEFAULT_APP_NAME),
        on_call=_on_call,
    )
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = client
    client.start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Ferma il client ARI alla rimozione dell'integrazione."""
    client: AriClient | None = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    if client:
        await client.async_close()
    return True
