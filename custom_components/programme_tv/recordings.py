"""Recordings of the programs by Free TV."""

import asyncio
import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_MARGIN_AFTER,
    CONF_MARGIN_BEFORE,
    DEFAULT_MARGIN_AFTER,
    DEFAULT_MARGIN_BEFORE,
    DOMAIN,
)
from .epg import Channel, Program
from .oqee import FreeTvClient, FreeTvError, Recording

_LOGGER = logging.getLogger(__name__)


class RecordingCoordinator(DataUpdateCoordinator[list[Recording]]):
    """Follow the recordings of Free TV, also changed from the television.

    Separate from the guide, which must stay available without Free TV.
    """

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} recordings",
            update_interval=timedelta(minutes=10),
        )
        self.data = []
        self._client = FreeTvClient(async_get_clientsession(hass))
        self._margin_before = timedelta(
            minutes=entry.options.get(CONF_MARGIN_BEFORE, DEFAULT_MARGIN_BEFORE)
        )
        self._margin_after = timedelta(
            minutes=entry.options.get(CONF_MARGIN_AFTER, DEFAULT_MARGIN_AFTER)
        )
        self._lock = asyncio.Lock()

    async def _async_update_data(self) -> list[Recording]:
        """Load the recordings."""
        try:
            await self._client.async_load_channels()
            return await self._client.async_get_recordings()
        except FreeTvError as err:
            raise UpdateFailed(f"Error reading the Free TV recordings: {err}") from err

    def _find(self, channel: Channel, program: Program) -> list[Recording]:
        """Return the recordings of a program."""
        channel_id = self._client.channel_id(channel.id)
        return [
            recording
            for recording in self.data
            if recording.channel_id == channel_id and recording.start == program.start
        ]

    def is_recorded(self, channel: Channel, program: Program) -> bool:
        """Return True if a program is, or will be, recorded."""
        return bool(self._find(channel, program))

    async def async_set_recording(
        self, channel: Channel, program: Program, enabled: bool
    ) -> None:
        """Schedule the recording of a program to come, or cancel it."""
        # One at a time: two calls together would record the program twice
        async with self._lock:
            try:
                await self._client.async_load_channels()
                # It may have been changed from the television
                self.async_set_updated_data(await self._client.async_get_recordings())
                recordings = self._find(channel, program)
                if enabled == bool(recordings):
                    return
                if enabled:
                    await self._async_record(channel, program)
                else:
                    await self._client.async_delete([rec.id for rec in recordings])
            except FreeTvError as err:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="free_tv_error",
                    translation_placeholders={"error": str(err)},
                ) from err
            await self.async_refresh()

    async def _async_record(self, channel: Channel, program: Program) -> None:
        """Schedule the recording of a program, within the quota."""
        channel_id = self._client.channel_id(channel.id)
        broadcast_id = (
            await self._client.async_find_broadcast(channel_id, program.start)
            if channel_id is not None
            else None
        )
        if broadcast_id is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="not_on_free_tv"
            )

        # The recording cannot start in the past
        margin_before = max(
            timedelta(0), min(self._margin_before, program.start - dt_util.utcnow())
        )
        # The limit is never raised here: beyond a threshold, Free charges for it
        quota = await self._client.async_get_quota()
        scheduled = sum(
            (rec.total_duration for rec in self.data if rec.upcoming), timedelta(0)
        )
        needed = margin_before + (program.end - program.start) + self._margin_after
        if quota.used + scheduled + needed > quota.limit:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="quota_exceeded",
                translation_placeholders={
                    "limit": str(int(quota.limit.total_seconds() // 3600))
                },
            )
        await self._client.async_record(broadcast_id, margin_before, self._margin_after)
