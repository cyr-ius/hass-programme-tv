"""Dashboard card and channel logos served to the Home Assistant frontend."""

from http import HTTPStatus
from pathlib import Path

from aiohttp import ClientError, web
from freebox_api.exceptions import AuthorizationError, HttpRequestError
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import (
    KEY_HASS,
    HomeAssistantView,
    StaticPathConfig,
)
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import CARD_FILENAME, CARD_URL, DOMAIN, LOGO_URL
from .coordinator import ProgramTVUpdateCoordinator
from .player import ChannelStreamView


class ChannelLogoView(HomeAssistantView):
    """Serve the channel logos.

    Browsers do not trust the certificate of the Freebox and cannot reach it
    from outside the local network, so Home Assistant relays the logos.
    """

    url = f"{LOGO_URL}/{{channel_id}}"
    name = f"api:{DOMAIN}:logo"

    async def get(self, request: web.Request, channel_id: str) -> web.Response:
        """Return the logo of a selected channel."""
        entries = request.app[KEY_HASS].config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        coordinator: ProgramTVUpdateCoordinator = entries[0].runtime_data
        try:
            logo = await coordinator.async_get_logo(channel_id)
        except AuthorizationError, HttpRequestError, ClientError, TimeoutError:
            return web.Response(status=HTTPStatus.BAD_GATEWAY)
        if logo is None:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        content, content_type = logo
        return web.Response(
            body=content,
            content_type=content_type,
            headers={"Cache-Control": "private, max-age=86400"},
        )


async def async_setup_frontend(hass: HomeAssistant) -> None:
    """Serve the logos, the channels and the dashboard card, and load the card."""
    hass.http.register_view(ChannelLogoView())
    hass.http.register_view(ChannelStreamView())
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                CARD_URL, str(Path(__file__).parent / "www" / CARD_FILENAME), False
            )
        ]
    )
    if "frontend" in hass.config.components:
        integration = await async_get_integration(hass, DOMAIN)
        add_extra_js_url(hass, f"{CARD_URL}?v={integration.version}")
