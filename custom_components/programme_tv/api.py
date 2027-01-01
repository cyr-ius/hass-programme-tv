"""Freebox API client for Programme TV integration."""

import logging
from http import HTTPStatus
from typing import Any
from urllib.parse import urljoin

from aiohttp import ClientError, ClientResponse
from freebox_api import Freepybox
from freebox_api.exceptions import AuthorizationError, HttpRequestError
from yarl import URL

from .const import API_VERSION, APP_DESC

_LOGGER = logging.getLogger(__name__)


class FreeboxApi(Freepybox):
    """Freebox API client keeping the application token in memory.

    The library persists the application token in a file; here it is handed
    over by the config entry instead, and read back after pairing to be stored
    in the config entry data.
    """

    def __init__(self, app_token: str | None = None) -> None:
        """Initialize."""
        super().__init__(APP_DESC, "", API_VERSION)
        self.app_token = app_token
        self.track_id: int | None = None

    def _readfile_app_token(
        self, token_file: Any
    ) -> tuple[str, int, dict[str, Any]] | tuple[None, None, None]:
        """Return the application token given at init (no pairing if set)."""
        if self.app_token is None:
            return (None, None, None)
        return (self.app_token, self.track_id or 0, self.app_desc)

    def _writefile_app_token(
        self,
        app_token: str,
        track_id: int,
        app_desc: dict[str, str],
        token_file: Any,
    ) -> None:
        """Keep the application token granted by the Freebox."""
        self.app_token = app_token
        self.track_id = track_id

    async def get_image(self, path: str) -> tuple[bytes, str] | None:
        """Return the content and the content type of a Freebox image."""
        # The session token must not be sent to another host: check the URL as
        # the library builds it, and do not follow the redirections
        base_url = self._access.base_url
        try:
            if URL(urljoin(base_url, path)).origin() != URL(base_url).origin():
                return None
        except ValueError:
            return None
        response = await self._access._perform_request(
            self._access.session.get, path, allow_redirects=False
        )
        # The library returns the raw response when it is not JSON
        if not isinstance(response, ClientResponse):
            return None
        async with response:
            if response.status != HTTPStatus.OK or response.content_type not in (
                "image/png",
                "image/jpeg",
                "image/gif",
                "image/webp",
            ):
                return None
            return await response.read(), response.content_type

    async def close(self) -> None:
        """Log out and always release the HTTP session, even if not logged in."""
        session = getattr(self, "_session", None)
        try:
            if getattr(self, "_access", None):
                await super().close()
        except (AuthorizationError, HttpRequestError, ClientError, TimeoutError) as err:
            # Only the type: the message may hold the raw login response
            _LOGGER.debug("Error closing Freebox session: %s", type(err).__name__)
        finally:
            if session is not None and not session.closed:
                await session.close()
