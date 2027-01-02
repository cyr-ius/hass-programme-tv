"""Reminders of the Programme TV integration."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, TypedDict

from homeassistant.components import persistent_notification
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

from .const import (
    CONF_REMINDER_DELAY,
    DEFAULT_REMINDER_DELAY,
    DOMAIN,
    EVENT_REMINDER,
)
from .epg import Channel, Program

if TYPE_CHECKING:
    from .coordinator import ProgramTVUpdateCoordinator

STORAGE_VERSION = 1
SAVE_DELAY = 1
# Largest schedule change for which a program is still the one chosen
MAX_SHIFT = timedelta(hours=3)
# The notifications are rendered as Markdown
MARKDOWN = re.compile(r"([\\`*_{}\[\]()<>#+!|~])")

# Channel identifier and start of the program
type ReminderKey = tuple[str, datetime]


class StoredReminder(TypedDict):
    """A chosen program, as stored."""

    channel_id: str
    title: str
    start: float
    end: float


class StoredShow(TypedDict):
    """A followed show, as stored."""

    channel_id: str
    title: str


class StoredNotification(TypedDict):
    """A reminder already notified, as stored."""

    channel_id: str
    start: float


class StoredData(TypedDict):
    """Content of the storage file."""

    reminders: list[StoredReminder]
    shows: list[StoredShow]
    notified: list[StoredNotification]


@dataclass(frozen=True, slots=True)
class Reminder:
    """A program to be reminded of."""

    channel: Channel
    program: Program
    followed: bool

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON serializable representation."""
        return {
            "channel_id": self.channel.id,
            "channel": self.channel.name,
            "followed": self.followed,
            **self.program.as_dict(),
        }


def _store(hass: HomeAssistant) -> Store[StoredData]:
    return Store(hass, STORAGE_VERSION, DOMAIN)


async def async_remove_store(hass: HomeAssistant) -> None:
    """Forget all the reminders."""
    await _store(hass).async_remove()


def _normalize(title: str) -> str:
    """Return the form of a title used to recognize a show."""
    return " ".join(title.split()).casefold()


class ReminderManager:
    """Keep the chosen programs and the followed shows, and notify them."""

    def __init__(
        self, hass: HomeAssistant, coordinator: ProgramTVUpdateCoordinator
    ) -> None:
        """Initialize."""
        self.hass = hass
        self._coordinator = coordinator
        self._delay = timedelta(
            minutes=coordinator.config_entry.options.get(
                CONF_REMINDER_DELAY, DEFAULT_REMINDER_DELAY
            )
        )
        self._store = _store(hass)
        self._programs: dict[ReminderKey, Program] = {}
        # The title is kept as displayed, the key holds its normalized form
        self._shows: dict[tuple[str, str], str] = {}
        self._notified: set[ReminderKey] = set()
        self._listeners: list[CALLBACK_TYPE] = []
        self._unsub_timer: CALLBACK_TYPE | None = None
        self._unsub_guide: CALLBACK_TYPE | None = None
        self.upcoming: list[Reminder] = []

    @property
    def count(self) -> int:
        """Return the number of chosen programs and followed shows."""
        return len(self._programs) + len(self._shows)

    @property
    def shows(self) -> list[dict[str, str]]:
        """Return the followed shows."""
        channels = self._coordinator.data
        return [
            {
                "channel_id": channel_id,
                "channel": channels[channel_id].name,
                "title": title,
            }
            for (channel_id, _), title in self._shows.items()
        ]

    async def async_start(self) -> None:
        """Load the reminders and follow the guide."""
        channels = self._coordinator.data
        if data := await self._store.async_load():
            # The channels removed from the options are forgotten
            self._programs = {
                (item["channel_id"], start): Program(
                    title=item["title"],
                    start=start,
                    end=dt_util.utc_from_timestamp(item["end"]),
                )
                for item in data["reminders"]
                if item["channel_id"] in channels
                and (start := dt_util.utc_from_timestamp(item["start"]))
            }
            self._shows = {
                (item["channel_id"], _normalize(item["title"])): item["title"]
                for item in data["shows"]
                if item["channel_id"] in channels
            }
            self._notified = {
                (item["channel_id"], dt_util.utc_from_timestamp(item["start"]))
                for item in data["notified"]
            }
        # The coordinator only refreshes the guide while it has a listener
        self._unsub_guide = self._coordinator.async_add_listener(self._async_update)
        self._async_update()

    async def async_stop(self) -> None:
        """Stop following the guide and save the reminders."""
        self._cancel_timer()
        if self._unsub_guide:
            self._unsub_guide()
            self._unsub_guide = None
            await self._store.async_save(self._data_to_save())

    @callback
    def async_add_listener(self, listener: CALLBACK_TYPE) -> Callable[[], None]:
        """Call a listener when the upcoming reminders change."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def has_reminder(self, channel_id: str, program: Program) -> bool:
        """Return True if this broadcast was chosen."""
        return (channel_id, program.start) in self._programs

    def is_followed(self, channel_id: str, title: str) -> bool:
        """Return True if the show is followed."""
        return (channel_id, _normalize(title)) in self._shows

    @callback
    def async_set_reminder(
        self, channel_id: str, program: Program, enabled: bool
    ) -> None:
        """Choose a broadcast, or cancel its reminder."""
        if enabled:
            self._programs[channel_id, program.start] = program
        else:
            self._programs.pop((channel_id, program.start), None)
        self._async_changed()

    @callback
    def async_follow_show(self, channel_id: str, title: str, enabled: bool) -> None:
        """Follow all the broadcasts of a show, or stop following it."""
        key = (channel_id, _normalize(title))
        if enabled:
            self._shows[key] = title.strip()
        else:
            self._shows.pop(key, None)
        self._async_changed()

    @callback
    def _async_changed(self) -> None:
        self._async_save()
        self._async_update()

    @callback
    def _async_save(self) -> None:
        self._store.async_delay_save(self._data_to_save, SAVE_DELAY)

    def _data_to_save(self) -> StoredData:
        return {
            "reminders": [
                {
                    "channel_id": channel_id,
                    "title": program.title,
                    "start": program.start.timestamp(),
                    "end": program.end.timestamp(),
                }
                for (channel_id, _), program in self._programs.items()
            ],
            "shows": [
                {"channel_id": channel_id, "title": title}
                for (channel_id, _), title in self._shows.items()
            ],
            "notified": [
                {"channel_id": channel_id, "start": start.timestamp()}
                for channel_id, start in self._notified
            ],
        }

    def _in_guide(self, channel: Channel, chosen: Program) -> Program:
        """Return a chosen program as the guide now describes it.

        It may have moved. It is kept as it was chosen when the guide does not
        know it: the schedule is loaded progressively after a restart.
        """
        title = _normalize(chosen.title)
        broadcasts = [
            program
            for program in channel.programs
            if _normalize(program.title) == title
            and abs(program.start - chosen.start) <= MAX_SHIFT
        ]
        if not channel.programs or channel.programs[-1].end <= chosen.start:
            return chosen
        return min(
            broadcasts,
            key=lambda program: abs(program.start - chosen.start),
            default=chosen,
        )

    @callback
    def _async_update(self, _now: datetime | None = None) -> None:
        """Notify what is due, then wait for the next change."""
        now = dt_util.utcnow()
        channels = self._coordinator.data

        programs: dict[ReminderKey, Program] = {}
        for (channel_id, _), chosen in self._programs.items():
            program = self._in_guide(channels[channel_id], chosen)
            if program.start > now:
                programs[channel_id, program.start] = program
        notified = {key for key in self._notified if key[1] > now}
        changed = programs.keys() != self._programs.keys()
        self._programs = programs

        upcoming = {
            key: Reminder(
                channels[key[0]], program, self.is_followed(key[0], program.title)
            )
            for key, program in programs.items()
        }
        for channel_id in {channel_id for channel_id, _ in self._shows}:
            channel = channels[channel_id]
            for program in channel.programs:
                if program.start > now and self.is_followed(channel_id, program.title):
                    upcoming[channel_id, program.start] = Reminder(
                        channel, program, True
                    )
        self.upcoming = sorted(
            upcoming.values(), key=lambda reminder: reminder.program.start
        )

        for key, reminder in upcoming.items():
            if key not in notified and reminder.program.start - self._delay <= now:
                notified.add(key)
                self._async_notify(reminder)
        if changed or notified != self._notified:
            self._notified = notified
            self._async_save()

        # Next notification, or next program to start
        self._cancel_timer()
        times = [
            time
            for _, start in upcoming
            for time in (start - self._delay, start)
            if time > now
        ]
        if times:
            self._unsub_timer = async_track_point_in_utc_time(
                self.hass, self._async_timer, min(times)
            )
        for listener in list(self._listeners):
            listener()

    @callback
    def _async_timer(self, now: datetime) -> None:
        self._unsub_timer = None
        self._async_update()

    @callback
    def _cancel_timer(self) -> None:
        if self._unsub_timer:
            self._unsub_timer()
            self._unsub_timer = None

    @callback
    def _async_notify(self, reminder: Reminder) -> None:
        """Show a notification and fire the event for the automations."""
        channel, program = reminder.channel, reminder.program
        start, end = (
            dt_util.as_local(time).strftime("%H:%M")
            for time in (program.start, program.end)
        )
        lines = [f"{channel.name} · {start} – {end}", program.subtitle]
        persistent_notification.async_create(
            self.hass,
            "\n\n".join(MARKDOWN.sub(r"\\\1", line) for line in lines if line),
            title=program.title,
            # The next broadcast of a show replaces the previous one
            notification_id=f"{DOMAIN}_{slugify(f'{channel.id} {program.title}')}",
        )
        self.hass.bus.async_fire(EVENT_REMINDER, reminder.as_dict())
