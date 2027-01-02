"""Fixtures for Programme TV tests."""

import sys
from collections.abc import Generator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry

from custom_components.programme_tv.const import (
    CONF_APP_TOKEN,
    CONF_CHANNELS,
    DOMAIN,
)

HOST = "mafreebox.freebox.fr"
PORT = 443
APP_TOKEN = "stored-token"
GRANTED_TOKEN = "granted-token"
CHANNEL_ID = "uuid-webtv-201"

CHANNELS = {
    CHANNEL_ID: {
        "name": "France 2",
        "short_name": "F2",
        "logo_url": "/api/v3/tv/img/channels/logos68x60/uuid-webtv-201.png",
    }
}
BOUQUET = [
    {"uuid": CHANNEL_ID, "streams": [{"rtsp": "rtsp://mafreebox.freebox.fr/f2"}]}
]
LOGO = (b"png", "image/png")


def programs_by_channel(channel_id: str, date: int) -> dict[str, Any]:
    """Return a slot of the guide like the Freebox: 2 hours, aligned on 7200 s.

    The long program overlaps the next slot, and is returned in both.
    """
    assert date % 7200 == 0
    return {
        f"{start}_hash": {
            "id": f"pluri_{start}",
            "title": f"Program {start}",
            "date": start,
            "duration": 7200,
            "category_name": "Film",
        }
        for start in (date - 3600, date + 3600)
    }


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """Return a configured entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        title="Programme TV",
        data={"host": HOST, "port": PORT, CONF_APP_TOKEN: APP_TOKEN},
        options={CONF_CHANNELS: [CHANNEL_ID]},
    )


@pytest.fixture
def mock_freebox() -> Generator[MagicMock]:
    """Mock the Freebox API client used by the config flow and coordinator.

    The returned mock records each client instance in `instances` and the
    token each one was created with in `tokens`.
    """
    factory = MagicMock()
    factory.instances = []
    factory.tokens = []

    def _create(app_token: str | None = None) -> MagicMock:
        fbx = MagicMock()
        fbx.app_token = app_token or GRANTED_TOKEN
        fbx.open = AsyncMock()
        fbx.close = AsyncMock()
        fbx.get_permissions = AsyncMock(return_value={"tv": True})
        fbx.tv.get_tv_channels = AsyncMock(return_value=CHANNELS)
        fbx.tv.get_tv_default_bouquet_channels = AsyncMock(return_value=BOUQUET)
        fbx.tv.get_tv_programs_by_channel = AsyncMock(side_effect=programs_by_channel)
        fbx.get_image = AsyncMock(return_value=LOGO)
        factory.configure(fbx)
        factory.instances.append(fbx)
        factory.tokens.append(app_token)
        return fbx

    # Hook allowing tests to tweak each new instance (side effects...)
    factory.configure = MagicMock()

    with (
        patch("custom_components.programme_tv.config_flow.FreeboxApi", _create),
        patch("custom_components.programme_tv.coordinator.FreeboxApi", _create),
    ):
        yield factory


FFMPEG = """#!{python}
import pathlib, sys, time
if "-version" in sys.argv:
    print("ffmpeg version 8.0")
    sys.exit()
if "broken" in sys.argv[sys.argv.index("-i") + 1]:
    sys.exit("Connection timed out")
playlist = pathlib.Path(sys.argv[-1])
playlist.with_name("segment0.ts").write_bytes(b"video")
playlist.write_text("#EXTINF:2," * 2)
time.sleep(60)
"""


@pytest.fixture(autouse=True)
async def ffmpeg(hass: HomeAssistant, tmp_path: Path) -> None:
    """Replace ffmpeg: a segment is written at once, unless the source is broken."""
    binary = tmp_path / "ffmpeg"
    binary.write_text(FFMPEG.format(python=sys.executable))
    binary.chmod(0o755)
    assert await async_setup_component(
        hass, "ffmpeg", {"ffmpeg": {"ffmpeg_bin": str(binary)}}
    )
