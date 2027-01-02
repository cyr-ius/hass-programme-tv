"""Sensor of the Programme TV integration."""

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ProgramTVConfigEntry
from .const import DOMAIN
from .reminders import ReminderManager


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ProgramTVConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensor."""
    async_add_entities([NextReminderSensor(entry)])


class NextReminderSensor(SensorEntity):
    """Start of the next program to be reminded of.

    Not a CoordinatorEntity: the reminders are kept by Home Assistant, and stay
    valid while the Freebox is unreachable.
    """

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "next_reminder"
    _unrecorded_attributes = frozenset({"reminders", "followed_shows"})

    def __init__(self, entry: ProgramTVConfigEntry) -> None:
        """Initialize."""
        self._reminders: ReminderManager = entry.runtime_data.reminders
        self._attr_unique_id = f"{entry.entry_id}_next_reminder"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Follow the reminders."""
        self.async_on_remove(
            self._reminders.async_add_listener(self.async_write_ha_state)
        )

    @property
    def native_value(self) -> datetime | None:
        """Return the start of the next program."""
        upcoming = self._reminders.upcoming
        return upcoming[0].program.start if upcoming else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the next program, all the reminders and the followed shows."""
        reminders = []
        for reminder in self._reminders.upcoming:
            data = reminder.as_dict()
            # Long, and available in the event and in the action
            data.pop("description")
            reminders.append(data)
        following = reminders[0] if reminders else {}
        return {
            "title": following.get("title"),
            "channel": following.get("channel"),
            "reminders": reminders,
            "followed_shows": self._reminders.shows,
        }
