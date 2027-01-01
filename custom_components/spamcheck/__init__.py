"""Integrazione SpamCheck: gestione delle chiamate inoltrate tramite Asterisk ARI."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import voluptuous as vol
from pathlib import Path

from homeassistant.components import panel_custom, webhook, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, callback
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
    AFTER_MUSIC_HANGUP,
    AFTER_MUSIC_VOICEMAIL,
    DEFAULT_AFTER_MUSIC,
    DEFAULT_APP_NAME,
    DEFAULT_AUDIOSOCKET_PORT,
    DEFAULT_HANGUP_DELAY,
    DOMAIN,
    EVENT_CALL,
    MAX_HANGUP_DELAY,
    OPT_AFTER_MUSIC,
    OPT_AUTO_ANSWER,
    OPT_HANGUP_DELAY,
    OPT_NORMAL_DELAY,
    OPT_NORMAL_TO_SPAM,
    DEFAULT_NORMAL_DELAY,
    MAX_NORMAL_DELAY,
    MIN_NORMAL_DELAY,
    OPT_MP3_MEDIA,
    OPT_MP3_PATH,
    OPT_MUSIC_VOLUME,
    DEFAULT_MUSIC_VOLUME,
    MIN_MUSIC_VOLUME,
    MAX_MUSIC_VOLUME,
    OPT_NOTES_NUMBERS,
    OPT_NOTES_PHRASE_1,
    OPT_NOTES_PHRASE_2,
    OPT_NOTES_SILENCE,
    OPT_NOTES_TODO,
    OPT_JAIL_NUMBERS,
    OPT_DISPLAY_NAME,
    OPT_ALERT_SPAM,
    OPT_ALERT_SUSPECT,
    OPT_JAIL_ACTION,
    JAIL_REJECT,
    JAIL_SPAM,
    DEFAULT_JAIL_ACTION,
    DEFAULT_NOTES_SILENCE,
    MIN_NOTES_SILENCE,
    MAX_NOTES_SILENCE,
    OPT_PHRASE_1,
    OPT_PHRASE_2,
    OPT_PHRASE_TRANSFER,
    OPT_PHRASES_EXT,
    OPT_IPQS_KEY,
    OPT_REP_PROVIDER,
    OPT_TELLOWS_KEY,
    OPT_TELLOWS_PARTNER,
    REP_IPQS,
    REP_OFF,
    REP_TELLOWS,
    SERVICE_ANSWER,
    SERVICE_HANGUP,
    SERVICE_PLAY,
    WEBHOOK_ID,
    WEBHOOK_LOG_ID,
    WEBHOOK_MSG_ID,
)
from .calls_log import CallLog, webhook_log_call, ws_list_calls
from .notes_log import NOTES_KEY, NotesLog, ws_list_notes
from .scenario import register_audio_view, run_scenario
from .history import CallHistory
from .phrases import clean_phrases
from . import reputation

PLATFORMS = [Platform.BUTTON, Platform.SENSOR, Platform.SELECT]
PANEL_URL_PATH_JS = "/spamcheck_panel/spamcheck-panel.js"
PANEL_URL_PATH_ICON = "/spamcheck_panel/spamcheck-icon.png"
INTEGRATION_VERSION = json.loads(
    (Path(__file__).parent / "manifest.json").read_text(encoding="utf-8")
).get("version", "0")

def _spamcheck_entry(hass: HomeAssistant) -> ConfigEntry:
    entries = hass.config_entries.async_entries(DOMAIN)
    if not entries:
        raise HomeAssistantError("SpamCheck non è configurato")
    return entries[0]


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): "spamcheck/settings/get"})
@callback
def ws_get_settings(hass: HomeAssistant, connection, msg) -> None:
    """Restituisce versione e impostazioni modificabili dal pannello."""
    try:
        options = _spamcheck_entry(hass).options
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "not_configured", str(err))
        return
    rep = reputation.get(hass)
    connection.send_result(
        msg["id"],
        {
            "version": INTEGRATION_VERSION,
            "hangup_delay": options.get(OPT_HANGUP_DELAY, DEFAULT_HANGUP_DELAY),
            "after_music": options.get(OPT_AFTER_MUSIC, DEFAULT_AFTER_MUSIC),
            "normal_to_spam": bool(options.get(OPT_NORMAL_TO_SPAM, False)),
            "normal_delay": options.get(OPT_NORMAL_DELAY, DEFAULT_NORMAL_DELAY),
            "phrase_1": options.get(OPT_PHRASE_1, ""),
            "phrase_transfer": options.get(OPT_PHRASE_TRANSFER, ""),
            "phrase_2": options.get(OPT_PHRASE_2, ""),
            "phrases_ext": clean_phrases(options.get(OPT_PHRASES_EXT)),
            "mp3_path": options.get(OPT_MP3_PATH, ""),
            "mp3_media": options.get(OPT_MP3_MEDIA) or {},
            "music_volume": options.get(OPT_MUSIC_VOLUME, DEFAULT_MUSIC_VOLUME),
            "notes_numbers": options.get(OPT_NOTES_NUMBERS, ""),
            "notes_phrase_1": options.get(OPT_NOTES_PHRASE_1, ""),
            "notes_phrase_2": options.get(OPT_NOTES_PHRASE_2, ""),
            "notes_silence": options.get(OPT_NOTES_SILENCE, DEFAULT_NOTES_SILENCE),
            "notes_todo": options.get(OPT_NOTES_TODO, ""),
            "jail_numbers": options.get(OPT_JAIL_NUMBERS, ""),
            "display_name": bool(options.get(OPT_DISPLAY_NAME, True)),
            "alert_spam": options.get(OPT_ALERT_SPAM, ""),
            "alert_suspect": options.get(OPT_ALERT_SUSPECT, ""),
            "jail_action": options.get(OPT_JAIL_ACTION, DEFAULT_JAIL_ACTION),
            "rep_provider": options.get(OPT_REP_PROVIDER, REP_OFF),
            "ipqs_key": options.get(OPT_IPQS_KEY, ""),
            "tellows_partner": options.get(OPT_TELLOWS_PARTNER, ""),
            "tellows_key": options.get(OPT_TELLOWS_KEY, ""),
            "rep_used": rep.used_this_month() if rep else 0,
            "rep_error": rep.last_error if rep else "",
        },
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): "spamcheck/settings/set",
        vol.Optional("hangup_delay"): vol.All(
            vol.Coerce(int), vol.Range(min=0, max=MAX_HANGUP_DELAY)
        ),
        vol.Optional("after_music"): vol.In([AFTER_MUSIC_HANGUP, AFTER_MUSIC_VOICEMAIL]),
        vol.Optional("normal_to_spam"): bool,
        vol.Optional("normal_delay"): vol.All(
            vol.Coerce(int), vol.Range(min=MIN_NORMAL_DELAY, max=MAX_NORMAL_DELAY)
        ),
        vol.Optional("phrase_1"): str,
        vol.Optional("phrase_transfer"): str,
        vol.Optional("phrase_2"): str,
        vol.Optional("phrases_ext"): [
            {
                vol.Required("ext"): str,
                vol.Optional("phrase_1", default=""): str,
                vol.Optional("phrase_2", default=""): str,
            }
        ],
        vol.Optional("mp3_path"): str,
        vol.Optional("mp3_media"): dict,
        vol.Optional("music_volume"): vol.All(
            vol.Coerce(int), vol.Range(min=MIN_MUSIC_VOLUME, max=MAX_MUSIC_VOLUME)
        ),
        vol.Optional("notes_numbers"): str,
        vol.Optional("notes_phrase_1"): str,
        vol.Optional("notes_phrase_2"): str,
        vol.Optional("notes_todo"): vol.Any(None, str),
        vol.Optional("jail_numbers"): str,
        vol.Optional("display_name"): bool,
        vol.Optional("alert_spam"): str,
        vol.Optional("alert_suspect"): str,
        vol.Optional("jail_action"): vol.In([JAIL_REJECT, JAIL_SPAM]),
        vol.Optional("rep_provider"): vol.In([REP_OFF, REP_IPQS, REP_TELLOWS]),
        vol.Optional("ipqs_key"): str,
        vol.Optional("tellows_partner"): str,
        vol.Optional("tellows_key"): str,
        vol.Optional("notes_silence"): vol.All(
            vol.Coerce(int), vol.Range(min=MIN_NOTES_SILENCE, max=MAX_NOTES_SILENCE)
        ),
    }
)
@callback
def ws_set_settings(hass: HomeAssistant, connection, msg) -> None:
    """Salva le impostazioni scelte dal pannello nelle opzioni dell'integrazione."""
    try:
        entry = _spamcheck_entry(hass)
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "not_configured", str(err))
        return
    changes = {
        key: msg[key]
        for key in (OPT_HANGUP_DELAY, OPT_AFTER_MUSIC, OPT_NORMAL_TO_SPAM, OPT_NORMAL_DELAY, OPT_PHRASE_1, OPT_PHRASE_TRANSFER, OPT_PHRASE_2, OPT_PHRASES_EXT, OPT_MP3_PATH, OPT_MP3_MEDIA, OPT_MUSIC_VOLUME, OPT_NOTES_NUMBERS, OPT_NOTES_PHRASE_1, OPT_NOTES_PHRASE_2, OPT_NOTES_SILENCE, OPT_NOTES_TODO, OPT_JAIL_NUMBERS, OPT_JAIL_ACTION, OPT_REP_PROVIDER, OPT_IPQS_KEY, OPT_TELLOWS_PARTNER, OPT_TELLOWS_KEY, OPT_DISPLAY_NAME, OPT_ALERT_SPAM, OPT_ALERT_SUSPECT)
        if key in msg
    }
    if OPT_PHRASES_EXT in changes:
        changes[OPT_PHRASES_EXT] = clean_phrases(changes[OPT_PHRASES_EXT])
    for key in (OPT_IPQS_KEY, OPT_TELLOWS_PARTNER, OPT_TELLOWS_KEY, OPT_ALERT_SPAM, OPT_ALERT_SUSPECT):
        if key in changes:
            changes[key] = changes[key].strip()
    # cambiato servizio: i risultati in memoria dell'altro servizio non valgono più
    rep = reputation.get(hass)
    if rep is not None and OPT_REP_PROVIDER in changes and changes[OPT_REP_PROVIDER] != entry.options.get(OPT_REP_PROVIDER, REP_OFF):
        rep.clear()
    hass.config_entries.async_update_entry(entry, options={**entry.options, **changes})
    connection.send_result(msg["id"], {"ok": True})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): "spamcheck/reputation/test", vol.Required("number"): str}
)
@websocket_api.async_response
async def ws_test_reputation(hass: HomeAssistant, connection, msg) -> None:
    """Prova del controllo spam su un numero (usa un controllo del mese, se non è già in memoria)."""
    rep = reputation.get(hass)
    try:
        options = dict(_spamcheck_entry(hass).options)
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "not_configured", str(err))
        return
    if rep is None:
        connection.send_error(msg["id"], "not_ready", "Controllo spam non pronto")
        return
    if options.get(OPT_REP_PROVIDER, REP_OFF) == REP_OFF:
        connection.send_result(msg["id"], {"ok": False, "testo": "Controllo spam spento: scegli il servizio e salva."})
        return
    r = await rep.async_check(options, msg["number"])
    if r is None:
        connection.send_result(msg["id"], {"ok": False, "testo": rep.last_error or "Numero non valido o controllo non riuscito"})
        return
    connection.send_result(
        msg["id"], {"ok": True, "testo": r["testo"], "livello": r["livello"], "usati": rep.used_this_month()}
    )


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
        webhook.async_register(
            hass,
            DOMAIN,
            "SpamCheck chiamate centralino",
            WEBHOOK_LOG_ID,
            webhook_log_call,
            allowed_methods=["GET", "POST"],
        )
        hass.data[DOMAIN]["webhook_registered"] = True
    if "call_log" not in hass.data[DOMAIN]:
        call_log = CallLog(hass)
        await call_log.async_load()
        hass.data[DOMAIN]["call_log"] = call_log
    if NOTES_KEY not in hass.data[DOMAIN]:
        notes_log = NotesLog(hass)
        await notes_log.async_load()
        hass.data[DOMAIN][NOTES_KEY] = notes_log
    server = await asyncio.start_server(
        lambda reader, writer: handle_connection(hass, entry, reader, writer),
        "0.0.0.0",
        DEFAULT_AUDIOSOCKET_PORT,
    )
    hass.data[DOMAIN][f"{entry.entry_id}_audiosocket"] = server

    if reputation.REP_KEY not in hass.data[DOMAIN]:
        rep_store = reputation.Reputation(hass)
        await rep_store.async_load()
        hass.data[DOMAIN][reputation.REP_KEY] = rep_store

    history = CallHistory(hass)
    await history.async_load()
    hass.data[DOMAIN]["history"] = history

    # Pannello "SpamCheck" nella barra laterale con la cronologia per numero
    if not hass.data[DOMAIN].get("panel_registered"):
        # Un errore del pannello non deve impedire l'avvio dell'integrazione
        try:
            websocket_api.async_register_command(hass, ws_get_settings)
            websocket_api.async_register_command(hass, ws_set_settings)
            websocket_api.async_register_command(hass, ws_list_calls)
            websocket_api.async_register_command(hass, ws_list_notes)
            websocket_api.async_register_command(hass, ws_test_reputation)
            await hass.http.async_register_static_paths(
                [
                    StaticPathConfig(
                        PANEL_URL_PATH_JS,
                        str(Path(__file__).parent / "frontend" / "spamcheck-panel.js"),
                        False,
                    ),
                    StaticPathConfig(
                        PANEL_URL_PATH_ICON,
                        str(Path(__file__).parent / "frontend" / "spamcheck-icon.png"),
                        False,
                    ),
                ]
            )
            await panel_custom.async_register_panel(
                hass,
                webcomponent_name="spamcheck-panel",
                frontend_url_path="spamcheck",
                module_url=f"{PANEL_URL_PATH_JS}?v={INTEGRATION_VERSION}",
                sidebar_title="SpamCheck",
                sidebar_icon="mdi:phone-alert",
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
