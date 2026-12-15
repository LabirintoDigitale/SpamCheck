"""Integrazione SpamCheck: gestione delle chiamate inoltrate tramite Asterisk ARI."""

from __future__ import annotations

import asyncio
from typing import Any

import voluptuous as vol
from homeassistant.components import webhook
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError

from .ari_client import AriClient
from .audiosocket import handle_connection, webhook_call
from .const import (
    CONF_APP_NAME,
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_USE_SSL,
    CONF_USERNAME,
    DEFAULT_APP_NAME,
    DEFAULT_AUDIOSOCKET_PORT,
    DOMAIN,
    EVENT_CALL,
    OPT_AUTO_ANSWER,
    SERVICE_ANSWER,
    SERVICE_HANGUP,
    SERVICE_PLAY,
    WEBHOOK_ID,
)
from .scenario import register_audio_view, run_scenario

PLATFORMS = [Platform.BUTTON]

SERVICE_CHANNEL_SCHEMA = vol.Schema({vol.Required("channel_id"): str})
SERVICE_PLAY_SCHEMA = vol.Schema(
    {vol.Required("channel_id"): str, vol.Required("media"): str}
)


def _clients(hass: HomeAssistant) -> list[AriClient]:
    return [
        value
        for key, value in hass.data.get(DOMAIN, {}).items()
        if isinstance(value, AriClient)
    ]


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


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Avvia il client ARI per questa configurazione."""
    register_audio_view(hass)

    async def _on_call(payload: dict[str, Any]) -> None:
        hass.bus.async_fire(EVENT_CALL, payload)
        if entry.options.get(OPT_AUTO_ANSWER):
            client = hass.data[DOMAIN][entry.entry_id]
            hass.async_create_background_task(
                run_scenario(
                    hass, entry, client, payload["channel_id"], payload.get("caller_number", "")
                ),
                f"spamcheck_scenario_{payload['channel_id']}",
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

    # AudioSocket: il dialplan manda qui l'audio della chiamata (porta TCP)
    if not hass.data[DOMAIN].get("webhook_registered"):
        webhook.async_register(hass, DOMAIN, "SpamCheck chiamata", WEBHOOK_ID, webhook_call)
        hass.data[DOMAIN]["webhook_registered"] = True
    server = await asyncio.start_server(
        lambda reader, writer: handle_connection(hass, entry, reader, writer),
        "0.0.0.0",
        DEFAULT_AUDIOSOCKET_PORT,
    )
    hass.data[DOMAIN][f"{entry.entry_id}_audiosocket"] = server

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Ferma il client ARI alla rimozione dell'integrazione."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        client: AriClient | None = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
        if client:
            await client.async_close()
        server: asyncio.Server | None = hass.data.get(DOMAIN, {}).pop(
            f"{entry.entry_id}_audiosocket", None
        )
        if server:
            server.close()
    return unload_ok
