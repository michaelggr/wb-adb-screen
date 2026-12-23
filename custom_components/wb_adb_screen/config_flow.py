"""Config flow for WB ADB Screen."""

from __future__ import annotations

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_NAME, CONF_PORT
from homeassistant.helpers import selector

from .const import (
    CONF_FALLBACK_HOST,
    CONF_MAC,
    CONF_WAKE_ENTITY,
    CONF_WAKE_ON_CAPTURE,
    DEFAULT_FALLBACK_HOST,
    DEFAULT_MAC,
    DEFAULT_NAME,
    DEFAULT_PORT,
    DEFAULT_WAKE_ENTITY,
    DOMAIN,
)
from . import normalize_mac, MAC_RE


class WbAdbScreenConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_import(self, user_input=None):
        return await self.async_step_user(user_input or {})

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            mac = normalize_mac(user_input.get(CONF_MAC, ""))
            if not MAC_RE.match(mac):
                errors[CONF_MAC] = "invalid_mac"
            else:
                await self.async_set_unique_id(mac)
                self._abort_if_unique_id_configured()
                user_input[CONF_MAC] = mac
                return self.async_create_entry(title=user_input.get(CONF_NAME, DEFAULT_NAME), data=user_input)

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Optional(CONF_NAME, default=DEFAULT_NAME): str,
                vol.Required(CONF_MAC, default=DEFAULT_MAC): str,
                vol.Optional(CONF_FALLBACK_HOST, default=DEFAULT_FALLBACK_HOST): str,
                vol.Optional(CONF_PORT, default=DEFAULT_PORT): selector.NumberSelector(
                    selector.NumberSelectorConfig(min=1, max=65535, mode=selector.NumberSelectorMode.BOX)
                ),
                vol.Optional(CONF_WAKE_ENTITY, default=DEFAULT_WAKE_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="button")
                ),
                vol.Optional(CONF_WAKE_ON_CAPTURE, default=True): bool,
            }),
            errors=errors,
        )

    @staticmethod
    def async_get_options_flow(config_entry):
        return WbAdbScreenOptionsFlow(config_entry)


class WbAdbScreenOptionsFlow(config_entries.OptionsFlow):
    """Allow changing wake settings without re-adding the integration."""

    def __init__(self, entry) -> None:
        self.entry = entry

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        data = {**self.entry.data, **self.entry.options}
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Optional(CONF_FALLBACK_HOST, default=data.get(CONF_FALLBACK_HOST, DEFAULT_FALLBACK_HOST)): str,
                vol.Optional(CONF_WAKE_ENTITY, default=data.get(CONF_WAKE_ENTITY, DEFAULT_WAKE_ENTITY)): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="button")
                ),
                vol.Optional(CONF_WAKE_ON_CAPTURE, default=data.get(CONF_WAKE_ON_CAPTURE, True)): bool,
            }),
        )
