"""Tests for the Programme TV media source."""

from collections.abc import Generator
from threading import Event
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components.media_player import BrowseError
from homeassistant.components.media_source import (
    Unresolvable,
    async_browse_media,
    async_resolve_media,
)
from homeassistant.components.stream.core import Segment
from homeassistant.components.stream.worker import StreamState, StreamWorkerError
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry

from .conftest import CHANNEL_ID

ROOT = "media-source://programme_tv"


@pytest.fixture
def mock_stream_worker() -> Generator[MagicMock]:
    """Replace the reading of the Freebox stream: a segment is received."""

    def _receive(
        source: str,
        pyav_options: dict[str, str],
        settings: Any,
        state: StreamState,
        converter: Any,
        quit_event: Event,
    ) -> None:
        assert source == "rtsp://mafreebox.freebox.fr/f2"
        assert pyav_options["rtsp_transport"] == "udp"
        Segment(0, b"", state.stream_id, dt_util.utcnow(), state.outputs)
        quit_event.wait()

    with (
        patch(
            "homeassistant.components.stream.worker.stream_worker",
            side_effect=_receive,
        ) as worker,
        patch("homeassistant.components.stream._should_retry", return_value=False),
    ):
        yield worker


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


# A stream waits for its viewers during 60 s before it stops
@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_browse_and_play_schedule(
    hass: HomeAssistant, mock_stream_worker: MagicMock
) -> None:
    """Test only the current program of a schedule can be played."""
    media = await async_browse_media(hass, f"{ROOT}/{CHANNEL_ID}")
    assert len(media.children) > 10
    assert [child.can_play for child in media.children[:3]] == [True, False, False]

    for media_id in (media.media_content_id, media.children[0].media_content_id):
        play = await async_resolve_media(hass, media_id, None)
        assert play.url.startswith("/api/hls/")
        assert play.mime_type == "application/vnd.apple.mpegurl"
    # Both share the stream of the channel
    assert mock_stream_worker.call_count == 1

    play = await async_resolve_media(hass, media.media_content_id, "media_player.vlc")
    assert play.url == "rtsp://mafreebox.freebox.fr/f2"


async def test_no_video_received(
    hass: HomeAssistant, mock_stream_worker: MagicMock
) -> None:
    """Test the error when the stream stops without any video."""
    mock_stream_worker.side_effect = StreamWorkerError("Connection timed out")
    with pytest.raises(Unresolvable, match="UDP"):
        await async_resolve_media(hass, f"{ROOT}/{CHANNEL_ID}", None)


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
