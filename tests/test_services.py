"""Tests for the Programme TV services."""

from datetime import timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry

from custom_components.programme_tv.const import DOMAIN, SERVICE_GET_PROGRAMS

from .conftest import CHANNEL_ID


@pytest.fixture(autouse=True)
async def setup_integration(
    hass: HomeAssistant, mock_freebox: MagicMock, config_entry: MockConfigEntry
) -> None:
    """Set up the integration."""
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)


async def _call(hass: HomeAssistant, **data: Any) -> dict[str, Any]:
    return await hass.services.async_call(
        DOMAIN, SERVICE_GET_PROGRAMS, data, blocking=True, return_response=True
    )


@pytest.mark.parametrize("channel", [CHANNEL_ID, "france 2"])
async def test_get_programs(hass: HomeAssistant, channel: str) -> None:
    """Test the programs are filtered by channel and period."""
    start = dt_util.now()
    end = start + timedelta(hours=3)
    response = await _call(
        hass,
        channels=[channel, CHANNEL_ID],
        start=start.isoformat(),
        end=end.isoformat(),
    )
    # A channel given twice is returned once
    (result,) = response["channels"]
    assert (result["id"], result["name"]) == (CHANNEL_ID, "France 2")
    # Programs of 2 hours: 2 or 3 of them overlap a period of 3 hours
    assert 2 <= len(result["programs"]) <= 3
    for program in result["programs"]:
        assert dt_util.parse_datetime(program["start"]) < end
        assert dt_util.parse_datetime(program["end"]) > start


@pytest.mark.parametrize(
    "data",
    [
        {"channels": ["unknown"]},
        {"start": "2027-01-01 20:00:00", "end": "2027-01-01 19:00:00"},
    ],
)
async def test_invalid_request(hass: HomeAssistant, data: dict[str, Any]) -> None:
    """Test an unknown channel and an inverted period are refused."""
    with pytest.raises(ServiceValidationError):
        await _call(hass, **data)


async def test_not_loaded(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """Test the service once the entry is unloaded."""
    await hass.config_entries.async_unload(config_entry.entry_id)
    with pytest.raises(ServiceValidationError):
        await _call(hass)
