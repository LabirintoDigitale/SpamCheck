"""Config flow di SpamCheck."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.data_entry_flow import FlowResult

from .ari_client import AriAuthError, AriClient, AriConnectionError
from .wyoming import describe, piper_voice_names
from .const import (
    CONF_APP_NAME,
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_USE_SSL,
    CONF_USERNAME,
    DEFAULT_AMI_USER,
    DEFAULT_APP_NAME,
    DEFAULT_AFTER_MUSIC,
    DEFAULT_HANGUP_DELAY,
    DEFAULT_HOST_HA,
    MAX_HANGUP_DELAY,
    DEFAULT_PIPER_PORT,
    DEFAULT_PORT,
    DEFAULT_SILENCE_SECONDS,
    DEFAULT_WHISPER_LANGUAGE,
    DEFAULT_WHISPER_PORT,
    DOMAIN,
    OPT_AMI_SECRET,
    OPT_AMI_USER,
    OPT_AUTO_ANSWER,
    AFTER_MUSIC_HANGUP,
    AFTER_MUSIC_VOICEMAIL,
    OPT_AFTER_MUSIC,
    OPT_HANGUP_DELAY,
    OPT_MP3_MEDIA,
    OPT_MP3_PATH,
    OPT_NOTIFY_EXTENSIONS,
    OPT_PHRASE_1,
    OPT_PHRASE_2,
    OPT_PHRASE_TRANSFER,
    OPT_PIPER_HOST,
    OPT_PIPER_PORT,
    OPT_PIPER_VOICE,
    OPT_SILENCE_SECONDS,
    OPT_WHISPER_HOST,
    OPT_WHISPER_LANGUAGE,
    OPT_WHISPER_PORT,
)

DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_PORT, default=DEFAULT_PORT): int,
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
        vol.Optional(CONF_USE_SSL, default=False): bool,
        vol.Optional(CONF_APP_NAME, default=DEFAULT_APP_NAME): str,
    }
)


def _options_schema(options: dict[str, Any], voices: list[str]) -> vol.Schema:
    def d(key: str, default: Any) -> Any:
        return options.get(key, default)

    if voices:
        voice_field = selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=voices,
                custom_value=True,
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        )
    else:
        voice_field = selector.TextSelector()

    return vol.Schema(
        {
            vol.Optional(OPT_AUTO_ANSWER, default=d(OPT_AUTO_ANSWER, False)): bool,
            vol.Optional(OPT_PHRASE_1, description={"suggested_value": d(OPT_PHRASE_1, "")}): selector.TextSelector(),
            vol.Optional(OPT_PHRASE_TRANSFER, description={"suggested_value": d(OPT_PHRASE_TRANSFER, "")}): selector.TextSelector(),
            vol.Optional(OPT_PIPER_HOST, default=d(OPT_PIPER_HOST, DEFAULT_HOST_HA)): str,
            vol.Optional(OPT_PIPER_PORT, default=d(OPT_PIPER_PORT, DEFAULT_PIPER_PORT)): int,
            vol.Optional(OPT_PIPER_VOICE, description={"suggested_value": d(OPT_PIPER_VOICE, "")}): voice_field,
            vol.Optional(OPT_PHRASE_2, description={"suggested_value": d(OPT_PHRASE_2, "")}): selector.TextSelector(),
            vol.Optional(OPT_WHISPER_HOST, default=d(OPT_WHISPER_HOST, DEFAULT_HOST_HA)): str,
            vol.Optional(OPT_WHISPER_PORT, default=d(OPT_WHISPER_PORT, DEFAULT_WHISPER_PORT)): int,
            vol.Optional(
                OPT_WHISPER_LANGUAGE, default=d(OPT_WHISPER_LANGUAGE, DEFAULT_WHISPER_LANGUAGE)
            ): str,
            vol.Optional(
                OPT_SILENCE_SECONDS, default=d(OPT_SILENCE_SECONDS, DEFAULT_SILENCE_SECONDS)
            ): vol.All(int, vol.Range(min=1, max=30)),
            vol.Optional(
                OPT_MP3_MEDIA, description={"suggested_value": d(OPT_MP3_MEDIA, None)}
            ): selector.MediaSelector(
                selector.MediaSelectorConfig(accept=["audio/*"])
            ),
            vol.Optional(OPT_MP3_PATH, description={"suggested_value": d(OPT_MP3_PATH, "")}): selector.TextSelector(),
            vol.Optional(
                OPT_HANGUP_DELAY, default=d(OPT_HANGUP_DELAY, DEFAULT_HANGUP_DELAY)
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=MAX_HANGUP_DELAY,
                    step=5,
                    unit_of_measurement="s",
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
            vol.Optional(
                OPT_AFTER_MUSIC, default=d(OPT_AFTER_MUSIC, DEFAULT_AFTER_MUSIC)
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[AFTER_MUSIC_HANGUP, AFTER_MUSIC_VOICEMAIL],
                    mode=selector.SelectSelectorMode.DROPDOWN,
                    translation_key="after_music",
                )
            ),
            vol.Optional(
                OPT_NOTIFY_EXTENSIONS,
                description={"suggested_value": d(OPT_NOTIFY_EXTENSIONS, "")},
            ): selector.TextSelector(),
            vol.Optional(
                OPT_AMI_USER, description={"suggested_value": d(OPT_AMI_USER, DEFAULT_AMI_USER)}
            ): selector.TextSelector(),
            vol.Optional(
                OPT_AMI_SECRET, description={"suggested_value": d(OPT_AMI_SECRET, "")}
            ): selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)),
        }
    )


class SpamCheckConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Configurazione tramite interfaccia Home Assistant."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Opzioni: scenario vocale."""
        return SpamCheckOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            await self.async_set_unique_id(
                f"{user_input[CONF_HOST]}:{user_input[CONF_PORT]}"
            )
            self._abort_if_unique_id_configured()

            client = AriClient(
                self.hass,
                host=user_input[CONF_HOST],
                port=user_input[CONF_PORT],
                username=user_input[CONF_USERNAME],
                password=user_input[CONF_PASSWORD],
                use_ssl=user_input[CONF_USE_SSL],
                app_name=user_input[CONF_APP_NAME],
                on_call=_noop,
            )
            try:
                await client.async_get_info()
            except AriAuthError:
                errors["base"] = "invalid_auth"
            except AriConnectionError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(
                    title=f"Asterisk {user_input[CONF_HOST]}", data=user_input
                )

        return self.async_show_form(
            step_id="user", data_schema=DATA_SCHEMA, errors=errors
        )


class SpamCheckOptionsFlow(config_entries.OptionsFlow):
    """Opzioni modificabili dopo la configurazione."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        if user_input is not None:
            # Il form non rimanda i campi vuoti: le opzioni esistenti vanno conservate
            # (per esempio il file musicale scelto dai Media), altrimenti si perdono a ogni salvataggio.
            merged = {**self.config_entry.options, **user_input}
            return self.async_create_entry(title="", data=merged)
        options = self.config_entry.options
        voices: list[str] = []
        try:
            info = await describe(
                options.get(OPT_PIPER_HOST, DEFAULT_HOST_HA),
                int(options.get(OPT_PIPER_PORT, DEFAULT_PIPER_PORT)),
            )
            voices = piper_voice_names(info)
        except Exception:  # noqa: BLE001
            voices = []  # Piper non raggiungibile: campo di testo libero
        return self.async_show_form(
            step_id="init",
            data_schema=_options_schema(options, voices),
        )


async def _noop(payload: dict[str, Any]) -> None:
    """Callback vuoto usato solo per il test di connessione."""
