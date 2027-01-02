"""Config flow for Programme TV integration."""

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from aiohttp import ClientError
from freebox_api.exceptions import AuthorizationError, HttpRequestError
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .api import FreeboxApi
from .const import (
    CONF_APP_TOKEN,
    CONF_CHANNELS,
    CONF_MARGIN_AFTER,
    CONF_MARGIN_BEFORE,
    CONF_RECORDING,
    CONF_REMINDER_DELAY,
    DEFAULT_HOST,
    DEFAULT_MARGIN_AFTER,
    DEFAULT_MARGIN_BEFORE,
    DEFAULT_PORT,
    DEFAULT_REMINDER_DELAY,
    DOMAIN,
    MAX_MARGIN,
    MAX_REMINDER_DELAY,
    MIN_REMINDER_DELAY,
)

_LOGGER = logging.getLogger(__name__)


def _minutes(minimum: int, maximum: int) -> vol.All:
    """Return the validator of a number of minutes."""
    return vol.All(
        NumberSelector(
            NumberSelectorConfig(
                min=minimum,
                max=maximum,
                mode=NumberSelectorMode.BOX,
                unit_of_measurement="min",
            )
        ),
        vol.Coerce(int),
    )


OPTIONS_SCHEMA = {
    vol.Required(CONF_REMINDER_DELAY, default=DEFAULT_REMINDER_DELAY): _minutes(
        MIN_REMINDER_DELAY, MAX_REMINDER_DELAY
    ),
    vol.Required(CONF_RECORDING, default=False): BooleanSelector(),
    vol.Required(CONF_MARGIN_BEFORE, default=DEFAULT_MARGIN_BEFORE): _minutes(
        0, MAX_MARGIN
    ),
    vol.Required(CONF_MARGIN_AFTER, default=DEFAULT_MARGIN_AFTER): _minutes(
        0, MAX_MARGIN
    ),
}


def _channels_schema(channels: dict[str, Any]) -> vol.Schema:
    """Return the channels selection schema."""
    options = [
        SelectOptionDict(value=uuid, label=channel["name"])
        for uuid, channel in channels.items()
    ]
    return vol.Schema(
        {
            vol.Required(CONF_CHANNELS): SelectSelector(
                SelectSelectorConfig(
                    options=options,
                    mode=SelectSelectorMode.DROPDOWN,
                    multiple=True,
                    sort=True,
                )
            )
        }
    )


class ProgramTVConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow."""

    VERSION = 1
    MINOR_VERSION = 1

    def __init__(self) -> None:
        """Initialize config flow."""
        self._data: dict[str, Any] = {}
        self._channels: dict[str, Any] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        if user_input is not None:
            self._data = user_input
            if self.source == "reconfigure":
                # Keep the current application token, valid for the same Freebox
                entry = self._get_reconfigure_entry()
                self._data[CONF_APP_TOKEN] = entry.data.get(CONF_APP_TOKEN)
            return await self.async_step_link()

        data_schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=DEFAULT_HOST): str,
                vol.Required(CONF_PORT, default=DEFAULT_PORT): int,
            }
        )
        if self.source == "reconfigure":
            entry = self._get_reconfigure_entry()
            data_schema = self.add_suggested_values_to_schema(data_schema, entry.data)

        return self.async_show_form(step_id="user", data_schema=data_schema)

    async def async_step_link(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Attempt to link with the Freebox router.

        Given a configured host, will ask the user to press the button
        to connect to the router.
        """
        if user_input is None:
            return self.async_show_form(step_id="link")

        errors = {}
        host = self._data[CONF_HOST]

        # Without application token, the Freebox asks to confirm the pairing
        fbx = FreeboxApi(self._data.get(CONF_APP_TOKEN))
        try:
            # Open connection and check authentication
            await fbx.open(host, str(self._data[CONF_PORT]))
            await fbx.get_permissions()

            # Check permissions and fetch channels
            self._channels = await fbx.tv.get_tv_channels() or {}

        except AuthorizationError as error:
            # Only the type: the message holds the raw login response
            _LOGGER.error(
                "The Freebox refused the authorization: %s", type(error).__name__
            )
            errors["base"] = "register_failed"
            # Drop the rejected token so that resubmitting this form
            # performs a fresh pairing.
            self._data.pop(CONF_APP_TOKEN, None)

        except HttpRequestError, ClientError, TimeoutError:
            _LOGGER.error("Error connecting to the Freebox router at %s", host)
            errors["base"] = "cannot_connect"

        except Exception:
            _LOGGER.exception(
                "Unknown error connecting with Freebox router at %s", host
            )
            errors["base"] = "unknown"

        finally:
            # Close connection
            await fbx.close()

        if not errors:
            self._data[CONF_APP_TOKEN] = fbx.app_token
            if self.source == "reconfigure":
                return self.async_update_reload_and_abort(
                    self._get_reconfigure_entry(), data=self._data
                )
            if self.source == "reauth":
                return self.async_update_reload_and_abort(
                    self._get_reauth_entry(), data=self._data
                )
            return await self.async_step_channels()

        return self.async_show_form(step_id="link", errors=errors)

    async def async_step_channels(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the channels step."""
        if user_input is not None:
            await self.async_set_unique_id(DOMAIN)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title="Programme TV", data=self._data, options=user_input
            )

        if not self._channels:
            return self.async_abort(reason="no_channels")

        return self.async_show_form(
            step_id="channels", data_schema=_channels_schema(self._channels)
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle re-authentication when the application token was revoked."""
        self._data = {
            CONF_HOST: entry_data[CONF_HOST],
            CONF_PORT: entry_data[CONF_PORT],
        }
        return await self.async_step_link()

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return options."""
        return ProgramTVOptionsFlowHandler()

    async_step_reconfigure = async_step_user


class ProgramTVOptionsFlowHandler(OptionsFlow):
    """Options flow."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial options step."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        if self.config_entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="not_loaded")

        coordinator = self.config_entry.runtime_data
        try:
            channels = await coordinator.api.tv.get_tv_channels()
        except HttpRequestError, ClientError, TimeoutError:
            return self.async_abort(reason="cannot_connect")

        if not channels:
            return self.async_abort(reason="no_channels")

        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                _channels_schema(channels).extend(OPTIONS_SCHEMA),
                self.config_entry.options,
            ),
        )
