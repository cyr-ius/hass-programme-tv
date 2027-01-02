"""Diagnostics of the Programme TV integration."""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from . import ProgramTVConfigEntry
from .const import CONF_APP_TOKEN

TO_REDACT = {CONF_APP_TOKEN, CONF_HOST}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ProgramTVConfigEntry
) -> dict[str, Any]:
    """Return the state of the guide, from the data already loaded."""
    coordinator = entry.runtime_data
    recordings = coordinator.recordings
    error = coordinator.last_exception
    return {
        "entry": {
            "data": async_redact_data(entry.data, TO_REDACT),
            "options": dict(entry.options),
        },
        "last_update_success": coordinator.last_update_success,
        # Only the type: the message may hold the address of the Freebox
        "last_error": type(error).__name__ if error else None,
        # Only counts: what the users watch is personal
        "reminders": {
            "upcoming": len(coordinator.reminders.upcoming),
            "followed_shows": len(coordinator.reminders.shows),
        },
        "recordings": {
            "last_update_success": recordings.last_update_success,
            "count": len(recordings.data),
        }
        if recordings
        else None,
        "channels": [
            {
                "id": channel.id,
                "name": channel.name,
                "has_logo": channel.logo_path is not None,
                "programs": len(channel.programs),
                "first_start": channel.programs[0].as_dict()["start"]
                if channel.programs
                else None,
                "last_end": channel.programs[-1].as_dict()["end"]
                if channel.programs
                else None,
            }
            for channel in coordinator.data.values()
        ],
    }
