"""Data Update Coordinator."""

import logging
from datetime import datetime, timedelta
from typing import Any

from aiohttp import ClientError
from freebox_api.exceptions import AuthorizationError, HttpRequestError
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import FreeboxApi
from .const import CONF_APP_TOKEN, CONF_CHANNELS, CONF_RECORDING, DOMAIN
from .epg import Channel, parse_programs
from .player import ChannelPlayer
from .recordings import RecordingCoordinator
from .reminders import ReminderManager

_LOGGER = logging.getLogger(__name__)

# The Freebox serves the guide by slots of 2 hours, aligned on the Unix epoch
SLOT_SECONDS = 7200
# Slots loaded during the setup; the others are loaded in the background
FIRST_SLOTS = 2
# Past slots kept to show what has just been broadcast
PAST_SLOTS = 2
# Age from which a slot is read again, to follow the schedule changes
SLOT_MAX_AGE = timedelta(hours=12)
# Raised "from None" with a fixed text: the exception of the library holds the raw
# login response, which Home Assistant would log with the traceback
AUTH_FAILED = "The Freebox refused the authorization"


class ProgramTVUpdateCoordinator(DataUpdateCoordinator[dict[str, Channel]]):
    """Keep the schedule of the selected channels until the end of tomorrow."""

    api: FreeboxApi
    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry):
        """Initialize."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(hours=1),
        )
        self.host: str = entry.data[CONF_HOST]
        self.port: int = entry.data[CONF_PORT]
        self.app_token: str | None = entry.data.get(CONF_APP_TOKEN)
        self._channel_ids: list[str] = entry.options.get(CONF_CHANNELS, [])
        self._slots: dict[tuple[str, int], tuple[datetime, list[dict[str, Any]]]] = {}
        self._logos: dict[str, tuple[bytes, str]] = {}
        self.reminders = ReminderManager(hass, self)
        self.player = ChannelPlayer(hass)
        # Only on request: this relies on an undocumented API
        self.recordings = (
            RecordingCoordinator(hass, entry)
            if entry.options.get(CONF_RECORDING)
            else None
        )

    async def _async_setup(self) -> None:
        """Open the Freebox session."""
        if not self.app_token:
            # Without token the library would start a new pairing and wait
            # for a confirmation on the Freebox: let the reauth flow do it.
            raise ConfigEntryAuthFailed("No application token")

        api = FreeboxApi(self.app_token)
        try:
            await api.open(self.host, str(self.port))
            # Open the session to check the application token
            await api.get_permissions()
        except AuthorizationError:
            await api.close()
            raise ConfigEntryAuthFailed(AUTH_FAILED) from None
        except (HttpRequestError, ClientError, TimeoutError) as err:
            await api.close()
            raise UpdateFailed(f"Error connecting to the Freebox: {err}") from err
        self.api = api

    def _wanted_slots(self, now: datetime) -> list[int]:
        """Return the slots from now to the end of tomorrow."""
        first = int(now.timestamp()) // SLOT_SECONDS * SLOT_SECONDS
        end = dt_util.start_of_local_day(dt_util.as_local(now).date()) + timedelta(
            days=2
        )
        slots = list(range(first, int(end.timestamp()), SLOT_SECONDS))
        # Do not delay the setup: the Freebox only serves about 15 requests/s
        return slots if self.data else slots[:FIRST_SLOTS]

    async def _async_update_data(self) -> dict[str, Channel]:
        """Load the missing slots and build the schedule of each channel."""
        now = dt_util.utcnow()
        slots = self._wanted_slots(now)
        oldest = slots[0] - PAST_SLOTS * SLOT_SECONDS
        self._slots = {
            key: slot for key, slot in self._slots.items() if key[1] >= oldest
        }

        try:
            known_channels = await self.api.tv.get_tv_channels() or {}
            # Sequential on purpose: the Freebox rejects parallel bursts.
            # Nearest slots first, so that an error costs the least useful ones.
            for slot in slots:
                for channel_id in self._channel_ids:
                    cached = self._slots.get((channel_id, slot))
                    if cached and now - cached[0] < SLOT_MAX_AGE:
                        continue
                    result = await self.api.tv.get_tv_programs_by_channel(
                        channel_id, slot
                    )
                    self._slots[channel_id, slot] = (now, list((result or {}).values()))
        except AuthorizationError:
            raise ConfigEntryAuthFailed(AUTH_FAILED) from None
        except (HttpRequestError, ClientError, TimeoutError) as err:
            raise UpdateFailed(f"Error updating data: {err}") from err

        raw_programs: dict[str, list[dict[str, Any]]] = {}
        for channel_id, slot in sorted(self._slots):
            raw_programs.setdefault(channel_id, []).extend(
                self._slots[channel_id, slot][1]
            )
        return {
            channel_id: Channel(
                id=channel_id,
                name=known_channels.get(channel_id, {}).get("name", channel_id),
                logo_path=known_channels.get(channel_id, {}).get("logo_url"),
                programs=parse_programs(raw_programs.get(channel_id, [])),
            )
            for channel_id in self._channel_ids
        }

    async def async_get_logo(self, channel_id: str) -> tuple[bytes, str] | None:
        """Return the logo of a selected channel and its content type."""
        if channel_id not in self._logos:
            channel = self.data.get(channel_id)
            if channel is None or not channel.logo_path:
                return None
            if (logo := await self.api.get_image(channel.logo_path)) is None:
                return None
            self._logos[channel_id] = logo
        return self._logos[channel_id]

    async def async_shutdown(self) -> None:
        """Stop the streams and close the Freebox session."""
        await super().async_shutdown()
        await self.player.async_shutdown()
        if hasattr(self, "api"):
            await self.api.close()
