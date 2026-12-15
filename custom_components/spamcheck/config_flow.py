"""Config flow di SpamCheck."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult

from .ari_client import AriAuthError, AriClient, AriConnectionError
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
    DEFAULT_PORT,
    DOMAIN,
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


def _options_schema(options: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Optional(
                CONF_AUTO_ANSWER, default=options.get(CONF_AUTO_ANSWER, False)
            ): bool,
            vol.Optional(
                CONF_AUTO_MEDIA, default=options.get(CONF_AUTO_MEDIA, "")
            ): str,
            vol.Optional(
                CONF_AUTO_HANGUP_DELAY,
                default=options.get(CONF_AUTO_HANGUP_DELAY, DEFAULT_AUTO_HANGUP_DELAY),
            ): vol.All(int, vol.Range(min=0, max=55)),
        }
    )


class SpamCheckConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Configurazione tramite interfaccia Home Assistant."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Opzioni: risposta automatica."""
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
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=_options_schema(self.config_entry.options),
        )


async def _noop(payload: dict[str, Any]) -> None:
    """Callback vuoto usato solo per il test di connessione."""
