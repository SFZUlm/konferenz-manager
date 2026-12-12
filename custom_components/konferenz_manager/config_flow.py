"""Config Flow: einmalige Einrichtung ohne Eingaben, Kennwort änderbar unter "Konfigurieren"."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .auth import hash_password
from .const import CONF_PASSWORD_HASH, DOMAIN

MIN_PASSWORD_LENGTH = 4


class KonferenzManagerConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return KonferenzOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None:
            return self.async_create_entry(title="Konferenz-Manager", data={})
        return self.async_show_form(step_id="user")


class KonferenzOptionsFlow(OptionsFlow):
    """Neues Kennwort für Bedienung und Upload festlegen."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            password = user_input["password"]
            if len(password) < MIN_PASSWORD_LENGTH:
                errors["password"] = "too_short"
            else:
                pw_hash = await self.hass.async_add_executor_job(hash_password, password)
                return self.async_create_entry(data={**self.config_entry.options, CONF_PASSWORD_HASH: pw_hash})
        schema = vol.Schema(
            {
                vol.Required("password"): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                )
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
