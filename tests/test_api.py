"""Tests for the Freebox API client."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import ClientResponse
from freebox_api import Freepybox
from freebox_api.exceptions import AuthorizationError

from custom_components.programme_tv.api import FreeboxApi
from custom_components.programme_tv.const import APP_DESC


def test_token_from_init() -> None:
    """Test the given token is used instead of a token file."""
    api = FreeboxApi("token")
    assert api.app_desc == APP_DESC
    assert api._readfile_app_token("") == ("token", 0, APP_DESC)


def test_token_from_pairing() -> None:
    """Test the token granted by the Freebox is kept in memory."""
    api = FreeboxApi()
    assert api._readfile_app_token("") == (None, None, None)

    api._writefile_app_token("granted", 12, APP_DESC, "")
    assert api.app_token == "granted"
    assert api.track_id == 12
    assert api._readfile_app_token("") == ("granted", 12, APP_DESC)


async def test_close_not_opened() -> None:
    """Test closing a client that was never opened."""
    await FreeboxApi("token").close()


async def test_close_releases_session_on_logout_error() -> None:
    """Test the HTTP session is closed even when the logout fails."""
    api = FreeboxApi("token")
    api._access = MagicMock()
    api._session = MagicMock(closed=False, close=AsyncMock())
    with patch.object(
        Freepybox, "close", AsyncMock(side_effect=AuthorizationError("logged out"))
    ):
        await api.close()
    api._session.close.assert_awaited_once()


@pytest.mark.parametrize("path", ["https://example.com/a.png", "//example.com/a.png"])
async def test_image_never_leaves_the_freebox(path: str) -> None:
    """Test the session token is not sent to another host."""
    api = FreeboxApi("token")
    api._access = MagicMock(get=AsyncMock())
    assert await api.get_image(path) is None
    api._access.get.assert_not_awaited()


@pytest.mark.parametrize(
    ("content_type", "expected"),
    [("image/png", (b"png", "image/png")), ("text/html", None)],
)
async def test_image(content_type: str, expected: tuple[bytes, str] | None) -> None:
    """Test only images are returned."""
    response = MagicMock(spec=ClientResponse, status=200, content_type=content_type)
    response.read = AsyncMock(return_value=b"png")
    api = FreeboxApi("token")
    api._access = MagicMock(get=AsyncMock(return_value=response))
    assert await api.get_image("/logo.png") == expected
