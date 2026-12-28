"""Connect to a Portal server."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import probatio
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import PortalAuthError, PortalClient, PortalError, normalize_url
from .const import DOMAIN

_URL = TextSelector(TextSelectorConfig(type=TextSelectorType.URL))
_KEY = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


class PortalConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the server's address and an API key."""

    async def _async_check(self, data: dict[str, Any]) -> dict[str, str]:
        """Normalize the address, try the key, and return any errors."""
        try:
            data[CONF_URL] = normalize_url(data[CONF_URL])
        except ValueError:
            return {CONF_URL: "invalid_url"}
        data[CONF_API_KEY] = data[CONF_API_KEY].strip()
        client = PortalClient(
            async_get_clientsession(self.hass), data[CONF_URL], data[CONF_API_KEY]
        )
        try:
            await client.async_viewers()
        except PortalAuthError:
            return {CONF_API_KEY: "invalid_auth"}
        except (PortalError, KeyError, TypeError):
            return {"base": "cannot_connect"}
        return {}

    async def _async_form(
        self, step: str, user_input: dict[str, Any] | None, defaults: Mapping[str, Any]
    ) -> tuple[ConfigFlowResult | None, dict[str, Any]]:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**defaults, **user_input}
            if not (errors := await self._async_check(data)):
                return None, data
        fields: dict[Any, Any] = {}
        if step != "reauth_confirm":
            suggested = (user_input or defaults).get(CONF_URL)
            fields[probatio.Required(CONF_URL, description={"suggested_value": suggested})] = _URL
        fields[probatio.Required(CONF_API_KEY)] = _KEY
        form = self.async_show_form(
            step_id=step, data_schema=probatio.Schema(fields), errors=errors
        )
        return form, {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Set up the server."""
        form, data = await self._async_form("user", user_input, {})
        return form or self.async_create_entry(title="Open WebUI Portal", data=data)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address or key."""
        entry = self._get_reconfigure_entry()
        form, data = await self._async_form("reconfigure", user_input, entry.data)
        return form or self.async_update_reload_and_abort(entry, data=data)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Handle a key that stopped working."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new key."""
        entry = self._get_reauth_entry()
        form, data = await self._async_form("reauth_confirm", user_input, entry.data)
        return form or self.async_update_reload_and_abort(entry, data=data)
