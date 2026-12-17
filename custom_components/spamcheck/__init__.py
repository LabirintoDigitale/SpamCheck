"""Integrazione SpamCheck: gestione delle chiamate inoltrate tramite Asterisk ARI."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import voluptuous as vol
from pathlib import Path

from homeassistant.components import panel_custom, webhook
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError

from .ari_client import AriClient
from .audiosocket import handle_connection, webhook_call, webhook_message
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
    WEBHOOK_MSG_ID,
)
from .scenario import register_audio_view, run_scenario
from .history import CallHistory

PLATFORMS = [Platform.BUTTON, Platform.SENSOR, Platform.SELECT]
PANEL_URL_PATH_JS = "/spamcheck_panel/spamcheck-panel.js"
INTEGRATION_VERSION = json.loads(
    (Path(__file__).parent / "manifest.json").read_text(encoding="utf-8")
).get("version", "0")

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


SETTINGS_FILE = "spamcheck_settings.json"
_LOGGER = logging.getLogger(__name__)


def _read_settings(path: str) -> dict[str, Any] | None:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_settings(path: str, options: dict[str, Any]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(options, f, ensure_ascii=False, indent=2)


async def _on_options_changed(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Salva le opzioni in /config, così sopravvivono alla reinstallazione."""
    path = hass.config.path(SETTINGS_FILE)
    await hass.async_add_executor_job(_write_settings, path, dict(entry.options))


async def _restore_options(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Ripristina le opzioni dal file di backup se l'integrazione è stata reinstallata."""
    path = hass.config.path(SETTINGS_FILE)
    saved = await hass.async_add_executor_job(_read_settings, path)
    if saved and not entry.options:
        hass.config_entries.async_update_entry(entry, options=saved)
        _LOGGER.warning("SpamCheck: opzioni ripristinate dal file %s", path)
    elif entry.options:
        await hass.async_add_executor_job(_write_settings, path, dict(entry.options))
    entry.async_on_unload(entry.add_update_listener(_on_options_changed))


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Avvia il client ARI per questa configurazione."""
    register_audio_view(hass)
    await _restore_options(hass, entry)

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
    # Il listener ARI non parte più: le chiamate passano da AudioSocket e i messaggi da AMI.
    # Il client resta disponibile per i servizi answer, hangup e play.

    # AudioSocket: il dialplan manda qui l'audio della chiamata (porta TCP)
    if not hass.data[DOMAIN].get("webhook_registered"):
        webhook.async_register(
            hass,
            DOMAIN,
            "SpamCheck chiamata",
            WEBHOOK_ID,
            webhook_call,
            allowed_methods=["GET", "POST"],
        )
        webhook.async_register(
            hass,
            DOMAIN,
            "SpamCheck messaggio",
            WEBHOOK_MSG_ID,
            webhook_message,
            allowed_methods=["GET", "POST"],
        )
        hass.data[DOMAIN]["webhook_registered"] = True
    server = await asyncio.start_server(
        lambda reader, writer: handle_connection(hass, entry, reader, writer),
        "0.0.0.0",
        DEFAULT_AUDIOSOCKET_PORT,
    )
    hass.data[DOMAIN][f"{entry.entry_id}_audiosocket"] = server

    history = CallHistory(hass)
    await history.async_load()
    hass.data[DOMAIN]["history"] = history

    # Pannello "SpamCheck" nella barra laterale con la cronologia per numero
    if not hass.data[DOMAIN].get("panel_registered"):
        # Un errore del pannello non deve impedire l'avvio dell'integrazione
        try:
            await hass.http.async_register_static_paths(
                [
                    StaticPathConfig(
                        PANEL_URL_PATH_JS,
                        str(Path(__file__).parent / "frontend" / "spamcheck-panel.js"),
                        False,
                    )
                ]
            )
            await panel_custom.async_register_panel(
                hass,
                webcomponent_name="spamcheck-panel",
                frontend_url_path="spamcheck",
                module_url=f"{PANEL_URL_PATH_JS}?v={INTEGRATION_VERSION}",
                sidebar_title="SpamCheck",
                sidebar_icon="mdi:shield-phone",
                require_admin=False,
            )
        except Exception:  # noqa: BLE001
            _LOGGER.exception("SpamCheck: pannello laterale non registrato")
        hass.data[DOMAIN]["panel_registered"] = True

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
