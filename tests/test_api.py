"""Tests for the Freebox API client."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import ClientResponse, ClientSession, web
from freebox_api import Freepybox
from freebox_api.access import Access
from freebox_api.exceptions import AuthorizationError
from pytest_aiohttp import AiohttpServer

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


def _opened_api(session: ClientSession | MagicMock, base_url: str) -> FreeboxApi:
    """Return a client whose Freebox session is already opened."""
    api = FreeboxApi("token")
    api._access = Access(session, base_url, "token", "app", 10)
    api._access.session_token = "session-token"
    return api


@pytest.mark.parametrize(
    "path",
    [
        "https://example.com/a.png",
        "//example.com/a.png",
        # Characters dropped when the URL is built
        "/\t/example.com/a.png",
        "/\n/example.com/a.png",
        "data:image/png,a",
    ],
)
async def test_image_never_leaves_the_freebox(path: str) -> None:
    """Test the session token is not sent to another host."""
    session = MagicMock(get=AsyncMock())
    api = _opened_api(session, "https://mafreebox.freebox.fr:443/api/v6/")
    assert await api.get_image(path) is None
    session.get.assert_not_awaited()


@pytest.mark.usefixtures("socket_enabled")
async def test_image_redirection_not_followed(aiohttp_server: AiohttpServer) -> None:
    """Test a redirection does not send the session token elsewhere."""
    requested = []

    async def handler(request: web.Request) -> web.Response:
        requested.append(request.path)
        if request.path == "/logo.png":
            raise web.HTTPFound("/elsewhere.png")
        return web.Response(body=b"png", content_type="image/png")

    app = web.Application()
    app.router.add_get("/{path:.*}", handler)
    server = await aiohttp_server(app)
    async with ClientSession() as session:
        api = _opened_api(session, str(server.make_url("/api/v6/")))
        assert await api.get_image("/logo.png") is None
        assert requested == ["/logo.png"]
        # The same image is returned when it is served directly
        assert await api.get_image("/elsewhere.png") == (b"png", "image/png")


@pytest.mark.parametrize(
    ("content_type", "expected"),
    [("image/png", (b"png", "image/png")), ("text/html", None)],
)
async def test_image(content_type: str, expected: tuple[bytes, str] | None) -> None:
    """Test only images are returned."""
    response = MagicMock(spec=ClientResponse, status=200, content_type=content_type)
    response.read = AsyncMock(return_value=b"png")
    session = MagicMock(get=AsyncMock(return_value=response))
    api = _opened_api(session, "https://mafreebox.freebox.fr:443/api/v6/")
    assert await api.get_image("/logo.png") == expected
