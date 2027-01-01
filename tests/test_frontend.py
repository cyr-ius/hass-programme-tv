"""Tests for the Programme TV card and logos."""

from http import HTTPStatus
from unittest.mock import AsyncMock, MagicMock

from freebox_api.exceptions import HttpRequestError
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from .conftest import CHANNEL_ID, LOGO

LOGO_PATH = f"/api/programme_tv/logo/{CHANNEL_ID}"


async def test_logo_and_card(
    hass: HomeAssistant,
    mock_freebox: MagicMock,
    config_entry: MockConfigEntry,
    hass_client,
    hass_client_no_auth,
) -> None:
    """Test the logos require authentication and only cover known channels."""
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    client = await hass_client()

    anonymous = await hass_client_no_auth()
    assert (await anonymous.get(LOGO_PATH)).status == HTTPStatus.UNAUTHORIZED

    api = config_entry.runtime_data.api
    api.get_image = AsyncMock(side_effect=HttpRequestError("boom"))
    assert (await client.get(LOGO_PATH)).status == HTTPStatus.BAD_GATEWAY

    api.get_image = AsyncMock(return_value=LOGO)
    response = await client.get(LOGO_PATH)
    assert response.status == HTTPStatus.OK
    assert (await response.read(), response.content_type) == LOGO

    unknown = await client.get("/api/programme_tv/logo/unknown")
    assert unknown.status == HTTPStatus.NOT_FOUND

    card = await client.get("/programme_tv/programme-tv-card.js")
    assert card.status == HTTPStatus.OK

    await hass.config_entries.async_unload(config_entry.entry_id)
    assert (await client.get(LOGO_PATH)).status == HTTPStatus.NOT_FOUND
