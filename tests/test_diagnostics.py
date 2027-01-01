"""Tests for the Programme TV diagnostics."""

import json
from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.programme_tv.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import APP_TOKEN, CHANNEL_ID, HOST


async def test_diagnostics(
    hass: HomeAssistant, mock_freebox: MagicMock, config_entry: MockConfigEntry
) -> None:
    """Test the guide is described without the token nor the host."""
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)
    (channel,) = diagnostics["channels"]
    assert channel["id"] == CHANNEL_ID
    assert channel["programs"] > 0
    assert diagnostics["last_update_success"] is True

    content = json.dumps(diagnostics)
    assert APP_TOKEN not in content
    assert HOST not in content
