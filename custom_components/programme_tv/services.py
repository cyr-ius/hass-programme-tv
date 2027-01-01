"""Services of the Programme TV integration."""

from datetime import timedelta

import voluptuous as vol
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .const import (
    ATTR_CHANNELS,
    ATTR_END,
    ATTR_START,
    DOMAIN,
    MAX_CHANNEL_LENGTH,
    MAX_CHANNELS,
    SERVICE_GET_PROGRAMS,
)
from .coordinator import ProgramTVUpdateCoordinator
from .epg import Channel

DEFAULT_PERIOD = timedelta(hours=24)

GET_PROGRAMS_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CHANNELS): vol.All(
            cv.ensure_list,
            [vol.All(cv.string, vol.Length(max=MAX_CHANNEL_LENGTH))],
            vol.Length(max=MAX_CHANNELS),
        ),
        vol.Optional(ATTR_START): cv.datetime,
        vol.Optional(ATTR_END): cv.datetime,
    }
)


def _select_channels(
    channels: dict[str, Channel], wanted: list[str] | None
) -> list[Channel]:
    """Return the channels matching the given identifiers or names, once each."""
    if not wanted:
        return list(channels.values())

    by_name = {channel.name.casefold(): channel for channel in channels.values()}
    selected: dict[str, Channel] = {}
    for key in wanted:
        channel = channels.get(key) or by_name.get(key.strip().casefold())
        if channel is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_channel",
                translation_placeholders={"channel": key},
            )
        selected[channel.id] = channel
    return list(selected.values())


async def _async_get_programs(call: ServiceCall) -> ServiceResponse:
    """Return the schedule of the channels over a period."""
    entries = call.hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="not_loaded"
        )
    coordinator: ProgramTVUpdateCoordinator = entries[0].runtime_data

    start = dt_util.as_utc(call.data.get(ATTR_START, dt_util.utcnow()))
    end = dt_util.as_utc(call.data.get(ATTR_END, start + DEFAULT_PERIOD))
    if end <= start:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="invalid_period"
        )

    return {
        "channels": [
            {
                "id": channel.id,
                "name": channel.name,
                "programs": [
                    program.as_dict()
                    for program in channel.programs_between(start, end)
                ],
            }
            for channel in _select_channels(
                coordinator.data, call.data.get(ATTR_CHANNELS)
            )
        ]
    }


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the services."""
    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_PROGRAMS,
        _async_get_programs,
        schema=GET_PROGRAMS_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
