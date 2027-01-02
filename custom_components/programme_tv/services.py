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
    ATTR_CHANNEL,
    ATTR_CHANNELS,
    ATTR_ENABLED,
    ATTR_END,
    ATTR_START,
    ATTR_TITLE,
    DOMAIN,
    MAX_CHANNEL_LENGTH,
    MAX_CHANNELS,
    MAX_REMINDERS,
    MAX_TITLE_LENGTH,
    SERVICE_FOLLOW_SHOW,
    SERVICE_GET_PROGRAMS,
    SERVICE_SET_RECORDING,
    SERVICE_SET_REMINDER,
)
from .coordinator import ProgramTVUpdateCoordinator
from .epg import Channel, Program

DEFAULT_PERIOD = timedelta(hours=24)

CHANNEL = vol.All(cv.string, vol.Length(max=MAX_CHANNEL_LENGTH))

GET_PROGRAMS_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CHANNELS): vol.All(
            cv.ensure_list,
            [CHANNEL],
            vol.Length(max=MAX_CHANNELS),
        ),
        vol.Optional(ATTR_START): cv.datetime,
        vol.Optional(ATTR_END): cv.datetime,
    }
)
# A program to choose, or not any more
SET_PROGRAM_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CHANNEL): CHANNEL,
        vol.Required(ATTR_START): cv.datetime,
        vol.Optional(ATTR_ENABLED, default=True): cv.boolean,
    }
)
FOLLOW_SHOW_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CHANNEL): CHANNEL,
        vol.Required(ATTR_TITLE): vol.All(
            cv.string, vol.Strip, vol.Length(min=1, max=MAX_TITLE_LENGTH)
        ),
        vol.Optional(ATTR_ENABLED, default=True): cv.boolean,
    }
)


def _coordinator(hass: HomeAssistant) -> ProgramTVUpdateCoordinator:
    """Return the loaded guide."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="not_loaded"
        )
    return entries[0].runtime_data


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
    coordinator = _coordinator(call.hass)
    reminders = coordinator.reminders
    recordings = coordinator.recordings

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
                    {
                        **program.as_dict(),
                        "reminder": reminders.has_reminder(channel.id, program),
                        "followed": reminders.is_followed(channel.id, program.title),
                        "recording": recordings.is_recorded(channel, program)
                        if recordings
                        else None,
                    }
                    for program in channel.programs_between(start, end)
                ],
            }
            for channel in _select_channels(
                coordinator.data, call.data.get(ATTR_CHANNELS)
            )
        ]
    }


def _check_limit(coordinator: ProgramTVUpdateCoordinator) -> None:
    """Refuse one more reminder when there are too many."""
    if coordinator.reminders.count >= MAX_REMINDERS:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="too_many_reminders",
            translation_placeholders={"max": str(MAX_REMINDERS)},
        )


def _select_program(
    coordinator: ProgramTVUpdateCoordinator, call: ServiceCall, *, upcoming: bool
) -> tuple[Channel, Program]:
    """Return the program of a call; it must not have started if upcoming."""
    (channel,) = _select_channels(coordinator.data, [call.data[ATTR_CHANNEL]])
    start = dt_util.as_utc(call.data[ATTR_START])
    program = next((prog for prog in channel.programs if prog.start == start), None)
    if program is None or (upcoming and start <= dt_util.utcnow()):
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="unknown_program"
        )
    return channel, program


async def _async_set_recording(call: ServiceCall) -> None:
    """Schedule the recording of a program by Free TV, or cancel it."""
    coordinator = _coordinator(call.hass)
    if coordinator.recordings is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="recording_disabled"
        )
    # Upcoming even to cancel: a recording already made must not be deleted
    channel, program = _select_program(coordinator, call, upcoming=True)
    await coordinator.recordings.async_set_recording(
        channel, program, call.data[ATTR_ENABLED]
    )


async def _async_set_reminder(call: ServiceCall) -> None:
    """Choose a program to be reminded of, or cancel its reminder."""
    coordinator = _coordinator(call.hass)
    enabled = call.data[ATTR_ENABLED]
    channel, program = _select_program(coordinator, call, upcoming=enabled)
    if enabled and not coordinator.reminders.has_reminder(channel.id, program):
        _check_limit(coordinator)
    coordinator.reminders.async_set_reminder(channel.id, program, enabled)


async def _async_follow_show(call: ServiceCall) -> None:
    """Follow all the broadcasts of a show, or stop following it."""
    coordinator = _coordinator(call.hass)
    (channel,) = _select_channels(coordinator.data, [call.data[ATTR_CHANNEL]])
    title = call.data[ATTR_TITLE]
    enabled = call.data[ATTR_ENABLED]
    if enabled and not coordinator.reminders.is_followed(channel.id, title):
        _check_limit(coordinator)
    coordinator.reminders.async_follow_show(channel.id, title, enabled)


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
    hass.services.async_register(
        DOMAIN, SERVICE_SET_REMINDER, _async_set_reminder, schema=SET_PROGRAM_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_SET_RECORDING, _async_set_recording, schema=SET_PROGRAM_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_FOLLOW_SHOW, _async_follow_show, schema=FOLLOW_SHOW_SCHEMA
    )
