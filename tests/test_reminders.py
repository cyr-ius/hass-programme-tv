"""Tests for the Programme TV reminders and their sensor."""

from datetime import datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
import voluptuous as vol
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.persistent_notification import (
    _async_get_or_create_notifications,
)
from homeassistant.const import STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.programme_tv.const import (
    DOMAIN,
    EVENT_REMINDER,
    SERVICE_FOLLOW_SHOW,
    SERVICE_SET_REMINDER,
)

from .conftest import CHANNEL_ID

NOW = datetime(2027, 1, 2, 12, 0, tzinfo=dt_util.UTC)
SHOW = "Le [Grand] Quiz"


class Guide:
    """Schedule served by the mocked Freebox."""

    def __init__(self) -> None:
        """Three broadcasts of a show, the last one tomorrow, and a film."""
        self.programs = {
            NOW + timedelta(hours=2): SHOW,
            NOW + timedelta(hours=3): "Film",
            NOW + timedelta(hours=5): SHOW.upper(),
            NOW + timedelta(hours=26): SHOW,
        }

    async def get(self, channel_id: str, slot: int) -> dict[str, Any]:
        """Return the programs starting in a slot."""
        return {
            str(start): {
                "title": title,
                "date": int(start.timestamp()),
                "duration": 3600,
            }
            for start, title in self.programs.items()
            if slot <= start.timestamp() < slot + 7200
        }


@pytest.fixture
async def guide(
    hass: HomeAssistant,
    mock_freebox: MagicMock,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> Guide:
    """Set up the integration with a known schedule."""
    freezer.move_to(NOW)
    guide = Guide()
    mock_freebox.configure.side_effect = lambda fbx: setattr(
        fbx.tv, "get_tv_programs_by_channel", AsyncMock(side_effect=guide.get)
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return guide


async def _call(hass: HomeAssistant, service: str, **data: Any) -> None:
    await hass.services.async_call(
        DOMAIN, service, {"channel": CHANNEL_ID, **data}, blocking=True
    )


async def _move_to(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, time: datetime
) -> None:
    freezer.move_to(time)
    async_fire_time_changed(hass, time)
    await hass.async_block_till_done(wait_background_tasks=True)


def _sensor(hass: HomeAssistant) -> Any:
    (entity_id,) = (
        entity.entity_id
        for entity in er.async_get(hass).entities.values()
        if entity.platform == DOMAIN
    )
    return hass.states.get(entity_id)


async def test_reminders(
    hass: HomeAssistant,
    guide: Guide,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test several programs are notified once each, even after a restart."""
    events = async_capture_events(hass, EVENT_REMINDER)
    assert _sensor(hass).state == STATE_UNKNOWN
    first, film = NOW + timedelta(hours=2), NOW + timedelta(hours=3)
    for start in (first, film):
        await _call(hass, SERVICE_SET_REMINDER, start=start.isoformat())
    state = _sensor(hass)
    assert dt_util.parse_datetime(state.state) == first
    assert state.attributes["title"] == SHOW
    assert len(state.attributes["reminders"]) == 2

    await _move_to(hass, freezer, first - timedelta(minutes=31))
    assert not events
    await _move_to(hass, freezer, first - timedelta(minutes=30))
    assert [event.data["title"] for event in events] == [SHOW]
    (notification,) = _async_get_or_create_notifications(hass).values()
    assert notification["title"] == SHOW

    await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(events) == 1

    # The sensor moves to the next program once the first one starts
    await _move_to(hass, freezer, first)
    assert dt_util.parse_datetime(_sensor(hass).state) == film
    # Cancelled before its notification
    await _call(hass, SERVICE_SET_REMINDER, start=film.isoformat(), enabled=False)
    await _move_to(hass, freezer, film)
    assert len(events) == 1
    assert _sensor(hass).state == STATE_UNKNOWN


async def test_follow_show(
    hass: HomeAssistant, guide: Guide, freezer: FrozenDateTimeFactory
) -> None:
    """Test a followed show is found again as the guide goes on."""
    events = async_capture_events(hass, EVENT_REMINDER)
    await _call(hass, SERVICE_FOLLOW_SHOW, title=SHOW)
    assert len(_sensor(hass).attributes["reminders"]) == 3

    # Not in the guide yet when the show was followed
    next_week = NOW + timedelta(days=7)
    guide.programs[next_week] = SHOW
    for day in range(1, 7):
        await _move_to(hass, freezer, NOW + timedelta(days=day))
    assert dt_util.parse_datetime(_sensor(hass).state) == next_week
    await _move_to(hass, freezer, next_week - timedelta(minutes=30))
    assert dt_util.parse_datetime(events[-1].data["start"]) == next_week

    await _call(hass, SERVICE_FOLLOW_SHOW, title=SHOW, enabled=False)
    state = _sensor(hass)
    assert (state.state, state.attributes["followed_shows"]) == (STATE_UNKNOWN, [])


async def test_moved_program(
    hass: HomeAssistant, guide: Guide, freezer: FrozenDateTimeFactory
) -> None:
    """Test a reminder follows its program when the schedule changes."""
    film = NOW + timedelta(hours=27)
    guide.programs[film] = "Concert"
    await _move_to(hass, freezer, NOW + timedelta(hours=12, minutes=5))
    await _call(hass, SERVICE_SET_REMINDER, start=film.isoformat())

    del guide.programs[film]
    guide.programs[film + timedelta(minutes=20)] = "Concert"
    await _move_to(hass, freezer, NOW + timedelta(hours=25))
    assert dt_util.parse_datetime(_sensor(hass).state) == film + timedelta(minutes=20)


@pytest.mark.parametrize(
    ("service", "data", "error"),
    [
        (
            SERVICE_SET_REMINDER,
            {"start": "2027-01-02 23:59:00"},
            ServiceValidationError,
        ),
        (SERVICE_FOLLOW_SHOW, {"title": "x" * 256}, vol.Invalid),
    ],
)
async def test_invalid_reminder(
    hass: HomeAssistant,
    guide: Guide,
    service: str,
    data: dict[str, Any],
    error: type[Exception],
) -> None:
    """Test an unknown program and a title too long are refused."""
    with pytest.raises(error):
        await _call(hass, service, **data)


async def test_limit(
    hass: HomeAssistant, guide: Guide, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test the number of reminders is limited."""
    monkeypatch.setattr("custom_components.programme_tv.services.MAX_REMINDERS", 1)
    await _call(hass, SERVICE_FOLLOW_SHOW, title=SHOW)
    with pytest.raises(ServiceValidationError):
        await _call(hass, SERVICE_FOLLOW_SHOW, title="Film")
