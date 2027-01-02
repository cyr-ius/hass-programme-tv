"""Tests for the Programme TV config flow."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from freebox_api.exceptions import AuthorizationError, HttpRequestError
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry

from custom_components.programme_tv.const import (
    CONF_APP_TOKEN,
    CONF_CHANNELS,
    CONF_MARGIN_AFTER,
    CONF_MARGIN_BEFORE,
    CONF_RECORDING,
    CONF_REMINDER_DELAY,
    DOMAIN,
)

from .conftest import APP_TOKEN, CHANNEL_ID, GRANTED_TOKEN, HOST, PORT


async def test_user_flow(hass: HomeAssistant, mock_freebox: MagicMock) -> None:
    """Test the full user flow stores the granted token in the entry data."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": HOST, "port": PORT}
    )
    assert result["step_id"] == "link"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "channels"
    # Pairing performed without token, connection closed afterwards
    assert mock_freebox.tokens == [None]
    mock_freebox.instances[0].close.assert_awaited_once()

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CHANNELS: [CHANNEL_ID]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"host": HOST, "port": PORT, CONF_APP_TOKEN: GRANTED_TOKEN}
    assert result["options"] == {CONF_CHANNELS: [CHANNEL_ID]}


@pytest.mark.parametrize(
    ("side_effect", "error"),
    [
        (AuthorizationError("raw login response"), "register_failed"),
        (HttpRequestError("boom"), "cannot_connect"),
        (TimeoutError, "cannot_connect"),
        (ValueError, "unknown"),
    ],
)
async def test_link_errors(
    hass: HomeAssistant,
    mock_freebox: MagicMock,
    caplog: pytest.LogCaptureFixture,
    side_effect: Exception,
    error: str,
) -> None:
    """Test errors during the link step, then recovery."""
    mock_freebox.configure.side_effect = lambda fbx: setattr(
        fbx, "get_permissions", AsyncMock(side_effect=side_effect)
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data={"host": HOST, "port": PORT}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}
    assert "raw login response" not in caplog.text
    mock_freebox.instances[0].close.assert_awaited_once()

    mock_freebox.configure.side_effect = None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "channels"


async def test_no_channels(hass: HomeAssistant, mock_freebox: MagicMock) -> None:
    """Test abort when the Freebox returns no channel."""
    mock_freebox.configure.side_effect = lambda fbx: setattr(
        fbx.tv, "get_tv_channels", AsyncMock(return_value=None)
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data={"host": HOST, "port": PORT}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_channels"


async def test_reconfigure_keeps_token(
    hass: HomeAssistant, mock_freebox: MagicMock, config_entry: MockConfigEntry
) -> None:
    """Test reconfigure reuses the stored token."""
    config_entry.add_to_hass(hass)
    result = await config_entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": "192.168.1.254", "port": 443}
    )
    assert result["step_id"] == "link"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert mock_freebox.tokens[0] == APP_TOKEN
    assert config_entry.data == {
        "host": "192.168.1.254",
        "port": 443,
        CONF_APP_TOKEN: APP_TOKEN,
    }


async def test_reconfigure_rejected_token(
    hass: HomeAssistant, mock_freebox: MagicMock, config_entry: MockConfigEntry
) -> None:
    """Test a rejected token is dropped so that the next attempt pairs again."""
    config_entry.add_to_hass(hass)
    result = await config_entry.start_reconfigure_flow(hass)
    mock_freebox.configure.side_effect = lambda fbx: setattr(
        fbx, "get_permissions", AsyncMock(side_effect=AuthorizationError("invalid"))
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": HOST, "port": PORT}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["errors"] == {"base": "register_failed"}

    mock_freebox.configure.side_effect = None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["reason"] == "reconfigure_successful"
    # Stored token rejected, new pairing, then reload with the granted token
    assert mock_freebox.tokens == [APP_TOKEN, None, GRANTED_TOKEN]
    assert config_entry.data[CONF_APP_TOKEN] == GRANTED_TOKEN


async def test_reauth(
    hass: HomeAssistant, mock_freebox: MagicMock, config_entry: MockConfigEntry
) -> None:
    """Test reauth performs a new pairing and stores the new token."""
    config_entry.add_to_hass(hass)
    result = await config_entry.start_reauth_flow(hass)
    assert result["step_id"] == "link"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_freebox.tokens[0] is None
    assert config_entry.data[CONF_APP_TOKEN] == GRANTED_TOKEN


async def test_already_configured(
    hass: HomeAssistant, mock_freebox: MagicMock, config_entry: MockConfigEntry
) -> None:
    """Test a single entry is allowed."""
    config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_options_flow(
    hass: HomeAssistant, mock_freebox: MagicMock, config_entry: MockConfigEntry
) -> None:
    """Test the options flow uses the loaded session."""
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_CHANNELS: []}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    # The recording relies on an undocumented API: disabled by default
    assert config_entry.options == {
        CONF_CHANNELS: [],
        CONF_REMINDER_DELAY: 30,
        CONF_RECORDING: False,
        CONF_MARGIN_BEFORE: 5,
        CONF_MARGIN_AFTER: 10,
    }


@pytest.mark.parametrize(
    ("channels", "reason"),
    [
        (AsyncMock(side_effect=HttpRequestError("boom")), "cannot_connect"),
        (AsyncMock(return_value={}), "no_channels"),
    ],
)
async def test_options_flow_errors(
    hass: HomeAssistant,
    mock_freebox: MagicMock,
    config_entry: MockConfigEntry,
    channels: AsyncMock,
    reason: str,
) -> None:
    """Test the options flow aborts on Freebox errors."""
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    config_entry.runtime_data.api.tv.get_tv_channels = channels
    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == reason


async def test_options_flow_not_loaded(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Test the options flow aborts when the entry is not loaded."""
    config_entry.add_to_hass(hass)
    assert config_entry.state is ConfigEntryState.NOT_LOADED
    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_loaded"
