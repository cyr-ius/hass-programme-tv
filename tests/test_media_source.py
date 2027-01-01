"""Tests for the Programme TV media source."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.components.media_player import BrowseError
from homeassistant.components.media_source import (
    Unresolvable,
    async_browse_media,
    async_resolve_media,
)
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry

from .conftest import CHANNEL_ID

ROOT = "media-source://programme_tv"


@pytest.fixture(autouse=True)
async def setup_integration(
    hass: HomeAssistant, mock_freebox: MagicMock, config_entry: MockConfigEntry
) -> None:
    """Set up the media source and the integration."""
    assert await async_setup_component(hass, "media_source", {})
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_browse_channels(hass: HomeAssistant) -> None:
    """Test the selected channels are listed with the current program."""
    media = await async_browse_media(hass, ROOT)
    assert len(media.children) == 1
    child = media.children[0]
    assert child.media_content_id == f"{ROOT}/{CHANNEL_ID}"
    assert child.title.startswith("France 2 – Program ")
    assert child.thumbnail == f"/api/programme_tv/logo/{CHANNEL_ID}"


async def test_browse_and_play_schedule(hass: HomeAssistant) -> None:
    """Test only the current program of a schedule can be played."""
    media = await async_browse_media(hass, f"{ROOT}/{CHANNEL_ID}")
    assert len(media.children) > 10
    assert [child.can_play for child in media.children[:3]] == [True, False, False]

    for media_id in (media.media_content_id, media.children[0].media_content_id):
        play = await async_resolve_media(hass, media_id, None)
        assert play.url == "rtsp://mafreebox.freebox.fr/f2"


async def test_unknown_channel(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Test an unknown channel, or one without stream."""
    with pytest.raises(BrowseError):
        await async_browse_media(hass, f"{ROOT}/unknown")

    tv = config_entry.runtime_data.api.tv
    tv.get_tv_default_bouquet_channels = AsyncMock(return_value=[])
    with pytest.raises(Unresolvable):
        await async_resolve_media(hass, f"{ROOT}/{CHANNEL_ID}", None)


async def test_not_loaded(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """Test the media source once the entry is unloaded."""
    await hass.config_entries.async_unload(config_entry.entry_id)
    with pytest.raises(BrowseError):
        await async_browse_media(hass, ROOT)
    with pytest.raises(Unresolvable):
        await async_resolve_media(hass, f"{ROOT}/{CHANNEL_ID}", None)
