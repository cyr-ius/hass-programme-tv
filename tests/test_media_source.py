"""Tests for the Programme TV media source."""

from datetime import timedelta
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
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant.typing import ClientSessionGenerator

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


async def test_browse_and_play_schedule(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_client_no_auth: ClientSessionGenerator,
) -> None:
    """Test only the current program can be played, and its stream is stopped."""
    media = await async_browse_media(hass, f"{ROOT}/{CHANNEL_ID}")
    assert len(media.children) > 10
    assert [child.can_play for child in media.children[:3]] == [True, False, False]

    plays = [
        await async_resolve_media(hass, media_id, None)
        for media_id in (media.media_content_id, media.children[0].media_content_id)
    ]
    # Both share the stream of the channel
    url = plays[0].url
    assert plays[1].url == url
    # The frontend refuses any other type, even "application/vnd.apple.mpegurl"
    assert plays[0].mime_type == "application/x-mpegURL"

    play = await async_resolve_media(hass, media.media_content_id, "media_player.vlc")
    assert play.url == "rtsp://mafreebox.freebox.fr/f2"

    # The players do not authenticate: only the files of a known stream are served
    client = await hass_client_no_auth()
    folder = url.rpartition("/")[0]
    (stream,) = config_entry.runtime_data.player._streams.values()
    directory = stream._directory
    (directory / "other").write_text("private")
    for path, status in (
        (url, 200),
        (f"{folder}/segment0.ts", 200),
        (f"{folder}/segment1.ts", 404),
        (f"{folder}/other", 404),
        ("/api/programme_tv/stream/unknown/index.m3u8", 404),
    ):
        assert (await client.get(path)).status == status, path

    # Kept while it is read, stopped afterwards
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=3))
    await hass.async_block_till_done()
    assert stream.running
    stream._last_access -= 11
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=6))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not stream.running
    assert not directory.exists()
    assert (await client.get(url)).status == 404


async def test_switch_channel(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Test the channel left by the viewer is stopped, not the one still watched."""
    player = config_entry.runtime_data.player
    for channel_id in ("left", "watched"):
        await player.async_get_url(channel_id, f"rtsp://{channel_id}")
    left, watched = player._streams.values()
    assert left.running
    left._last_access -= 5
    await player.async_get_url("new", "rtsp://new")
    assert not left.running
    assert watched.running
    assert list(player._streams) == ["watched", "new"]


async def test_unload_stops_stream(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Test ffmpeg does not outlive the integration."""
    await async_resolve_media(hass, f"{ROOT}/{CHANNEL_ID}", None)
    (stream,) = config_entry.runtime_data.player._streams.values()
    await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert not stream.running


async def test_no_video_received(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test the error when ffmpeg stops without any video."""
    bouquet = [{"uuid": CHANNEL_ID, "streams": [{"rtsp": "rtsp://broken"}]}]
    tv = config_entry.runtime_data.api.tv
    tv.get_tv_default_bouquet_channels = AsyncMock(return_value=bouquet)
    with pytest.raises(Unresolvable, match="UDP"):
        await async_resolve_media(hass, f"{ROOT}/{CHANNEL_ID}", None)
    assert "Connection timed out" in caplog.text
    assert not config_entry.runtime_data.player._streams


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
