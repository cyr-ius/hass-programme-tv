"""Tests for the Programme TV setup and coordinator."""

from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from freebox_api.exceptions import AuthorizationError, HttpRequestError
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.programme_tv.const import CONF_APP_TOKEN, DOMAIN

from .conftest import APP_TOKEN, CHANNEL_ID, HOST, PORT


async def test_setup_and_unload(
    hass: HomeAssistant, mock_freebox: MagicMock, config_entry: MockConfigEntry
) -> None:
    """Test setup uses the stored token and unload closes the session."""
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.LOADED
    assert mock_freebox.tokens == [APP_TOKEN]
    fbx = mock_freebox.instances[0]
    fbx.open.assert_awaited_once_with(HOST, str(PORT))

    # The schedule is completed in the background, until the end of tomorrow
    get_programs = fbx.tv.get_tv_programs_by_channel
    await hass.async_block_till_done(wait_background_tasks=True)
    channel = config_entry.runtime_data.data[CHANNEL_ID]
    assert channel.name == "France 2"
    starts = [program.start for program in channel.programs]
    assert starts == sorted(set(starts))
    tomorrow_end = dt_util.start_of_local_day() + timedelta(days=2)
    assert channel.programs[-1].end >= tomorrow_end

    # The slots already loaded are not requested again
    count = get_programs.await_count
    await config_entry.runtime_data.async_refresh()
    assert get_programs.await_count == count

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.NOT_LOADED
    fbx.close.assert_awaited()


def _reauth_flows(hass: HomeAssistant) -> list:
    return [
        flow
        for flow in hass.config_entries.flow.async_progress_by_handler(DOMAIN)
        if flow["context"]["source"] == SOURCE_REAUTH
    ]


async def test_setup_without_token_starts_reauth(
    hass: HomeAssistant, mock_freebox: MagicMock
) -> None:
    """Test a missing token triggers reauth without trying to pair."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, data={"host": HOST, "port": PORT}
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert mock_freebox.instances == []
    assert _reauth_flows(hass)


async def test_setup_rejected_token_starts_reauth(
    hass: HomeAssistant,
    mock_freebox: MagicMock,
    config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test a rejected token triggers reauth."""
    mock_freebox.configure.side_effect = lambda fbx: setattr(
        fbx,
        "get_permissions",
        AsyncMock(side_effect=AuthorizationError("raw response")),
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    mock_freebox.instances[0].close.assert_awaited_once()
    assert _reauth_flows(hass)
    assert "raw response" not in caplog.text


@pytest.mark.parametrize("error", [HttpRequestError("boom"), TimeoutError()])
async def test_setup_not_ready(
    hass: HomeAssistant,
    mock_freebox: MagicMock,
    config_entry: MockConfigEntry,
    error: Exception,
) -> None:
    """Test connection errors make the entry retry."""
    mock_freebox.configure.side_effect = lambda fbx: setattr(
        fbx, "open", AsyncMock(side_effect=error)
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    mock_freebox.instances[0].close.assert_awaited_once()


@pytest.mark.parametrize(
    ("error", "state"),
    [
        (HttpRequestError("boom"), ConfigEntryState.SETUP_RETRY),
        (AuthorizationError("revoked"), ConfigEntryState.SETUP_ERROR),
    ],
)
async def test_update_errors(
    hass: HomeAssistant,
    mock_freebox: MagicMock,
    config_entry: MockConfigEntry,
    error: Exception,
    state: ConfigEntryState,
) -> None:
    """Test errors while fetching the programs."""
    mock_freebox.configure.side_effect = lambda fbx: setattr(
        fbx.tv, "get_tv_programs_by_channel", AsyncMock(side_effect=error)
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is state


async def test_token_kept_in_entry_data(
    hass: HomeAssistant, mock_freebox: MagicMock, config_entry: MockConfigEntry
) -> None:
    """Test no token file is written: the token only lives in the entry."""
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.runtime_data.app_token == APP_TOKEN
    assert config_entry.data[CONF_APP_TOKEN] == APP_TOKEN


async def test_hourly_refresh(
    hass: HomeAssistant,
    mock_freebox: MagicMock,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test the guide keeps being refreshed once the schedule is loaded."""
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    get_channels = mock_freebox.instances[0].tv.get_tv_channels
    count = get_channels.await_count

    freezer.tick(timedelta(hours=1, minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert get_channels.await_count == count + 1
