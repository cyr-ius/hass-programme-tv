"""Tests for the recordings of Free TV."""

import json
import re
from datetime import timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)
from yarl import URL

from custom_components.programme_tv.const import (
    CONF_CHANNELS,
    CONF_MARGIN_AFTER,
    CONF_MARGIN_BEFORE,
    CONF_RECORDING,
    DOMAIN,
    SERVICE_GET_PROGRAMS,
    SERVICE_SET_RECORDING,
)
from custom_components.programme_tv.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.programme_tv.epg import Program

from .conftest import CHANNEL_ID

FREE_TV_CHANNEL = 270
OPTIONS = {
    CONF_CHANNELS: [CHANNEL_ID],
    CONF_RECORDING: True,
    CONF_MARGIN_BEFORE: 5,
    CONF_MARGIN_AFTER: 10,
}


class FakeFreeTv:
    """Free TV server, keeping the recordings."""

    def __init__(self) -> None:
        """Initialize."""
        self.logins = 0
        self.expired = False
        self.freebox_id = 201
        self.limit = 144000
        self.record_error: str | None = None
        self.down = False
        self.records: list[dict[str, Any]] = []
        self.requested: list[dict[str, Any]] = []

    def _answer(self, path: str, body: Any) -> Any:
        """Return the result of a request."""
        if path.endswith("/rights_proxad"):
            return {"token": "rights-secret"}
        if path.endswith("/service_plan"):
            channel = {"id": FREE_TV_CHANNEL, "freebox_id": self.freebox_id}
            return {"channels": {str(FREE_TV_CHANNEL): channel}}
        if path.endswith("/quota"):
            return {"current_use": 3600, "limit": self.limit}
        if path.endswith("/records/delete"):
            self.records = [
                r for r in self.records if r["id"] not in body["record_ids"]
            ]
            return None
        if path.endswith("/records"):
            if body is None:
                entries = [{"record": record} for record in self.records]
                return {"records": [{"key": "incoming", "entries": entries}]}
            self.requested.append(body)
            self.records.append(
                {
                    "id": f"record-{body['diffusion_id']}",
                    "channel_id": FREE_TV_CHANNEL,
                    "start_time": body["diffusion_id"],
                    "duration": 7200,
                    "margin_before": body["margin_before"],
                    "margin_after": body["margin_after"],
                }
            )
            return None
        # Guide: the programs of the Freebox mock start at the odd hours. The
        # identifier of a broadcast is its start, to find it back.
        slot = int(path.rpartition("/")[2])
        starts = range(slot + 3600, slot + 6 * 3600, 7200)
        return {
            "entries": [{"live": {"id": start, "start": start}} for start in starts]
        }

    async def handle(self, method: str, url: URL, data: Any) -> Any:
        """Answer a request."""
        status, content = 200, None
        if self.down:
            raise TimeoutError
        if url.path.endswith("/login"):
            self.logins += 1
            self.expired = False
            result = {"token": "login-secret", "profiles": [{"id": "profile-secret"}]}
            content = {"success": True, "result": result}
        elif self.expired:
            status, content = 401, {"success": False, "error": {"code": "expired"}}
        elif self.record_error and method.upper() == "POST":
            content = {"success": False, "error": {"msg": self.record_error}}
        else:
            content = {"success": True, "result": self._answer(url.path, data)}
        return AiohttpClientMockResponse(method, url, status=status, json=content)


@pytest.fixture
def free_tv(aioclient_mock: AiohttpClientMocker) -> FakeFreeTv:
    """Mock the Free TV server."""
    server = FakeFreeTv()
    for method in ("get", "post"):
        aioclient_mock.request(
            method, re.compile(r"https://api\.oqee\.net/.*"), side_effect=server.handle
        )
    return server


async def _setup(
    hass: HomeAssistant, entry: MockConfigEntry, **options: Any
) -> Program:
    """Set up the integration, and return a program to come."""
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, options={**OPTIONS, **options})
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    limit = dt_util.utcnow() + timedelta(minutes=10)
    programs = entry.runtime_data.data[CHANNEL_ID].programs
    return next(program for program in programs if program.start > limit)


async def _record(hass: HomeAssistant, program: Program, enabled: bool = True) -> None:
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_RECORDING,
        {
            "channel": CHANNEL_ID,
            "start": program.start.isoformat(),
            "enabled": enabled,
        },
        blocking=True,
    )


async def _recorded(hass: HomeAssistant) -> dict[str, bool | None]:
    """Return the recording state of the programs, by start."""
    response = await hass.services.async_call(
        DOMAIN, SERVICE_GET_PROGRAMS, {}, blocking=True, return_response=True
    )
    (channel,) = response["channels"]
    return {
        dt_util.parse_datetime(program["start"]): program["recording"]
        for program in channel["programs"]
    }


async def test_record_and_cancel(
    hass: HomeAssistant,
    mock_freebox: MagicMock,
    config_entry: MockConfigEntry,
    free_tv: FakeFreeTv,
) -> None:
    """Test a program is recorded once, shown as such, then cancelled."""
    program = await _setup(hass, config_entry)
    assert not any((await _recorded(hass)).values())

    # The session expired since the setup: it is opened again
    free_tv.expired = True
    await _record(hass, program)
    assert free_tv.logins == 2
    await _record(hass, program)
    assert free_tv.requested == [
        {
            "diffusion_id": int(program.start.timestamp()),
            "margin_before": 300,
            "margin_after": 600,
        }
    ]
    recorded = await _recorded(hass)
    assert [start for start, value in recorded.items() if value] == [program.start]

    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)
    assert diagnostics["recordings"] == {"last_update_success": True, "count": 1}
    assert "secret" not in json.dumps(diagnostics)

    await _record(hass, program, enabled=False)
    assert free_tv.records == []
    assert not any((await _recorded(hass)).values())


@pytest.mark.parametrize(
    ("server", "error", "key"),
    [
        ({"limit": 7200}, ServiceValidationError, "quota_exceeded"),
        ({"freebox_id": 999}, ServiceValidationError, "not_on_free_tv"),
        ({"record_error": "refused"}, HomeAssistantError, "free_tv_error"),
        ({"down": True}, HomeAssistantError, "free_tv_error"),
    ],
)
async def test_record_errors(
    hass: HomeAssistant,
    mock_freebox: MagicMock,
    config_entry: MockConfigEntry,
    free_tv: FakeFreeTv,
    server: dict[str, Any],
    error: type[HomeAssistantError],
    key: str,
) -> None:
    """Test nothing is recorded on error, and the guide stays available."""
    if "record_error" in server:
        program = await _setup(hass, config_entry)
        vars(free_tv).update(server)
    else:
        vars(free_tv).update(server)
        program = await _setup(hass, config_entry)
    assert config_entry.state is ConfigEntryState.LOADED
    with pytest.raises(error) as err:
        await _record(hass, program)
    assert err.value.translation_key == key
    assert free_tv.requested == []
    assert await _recorded(hass)


async def test_past_recording_is_kept(
    hass: HomeAssistant,
    mock_freebox: MagicMock,
    config_entry: MockConfigEntry,
    free_tv: FakeFreeTv,
) -> None:
    """Test a recording already made, or in progress, is never deleted."""
    await _setup(hass, config_entry)
    started = config_entry.runtime_data.data[CHANNEL_ID].programs[0]
    assert started.start <= dt_util.utcnow()
    free_tv.records = [{"id": "made"}]
    with pytest.raises(ServiceValidationError):
        await _record(hass, started, enabled=False)
    assert free_tv.records == [{"id": "made"}]


async def test_disabled(
    hass: HomeAssistant,
    mock_freebox: MagicMock,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """Test Free TV is never contacted unless the option is enabled."""
    program = await _setup(hass, config_entry, **{CONF_RECORDING: False})
    with pytest.raises(ServiceValidationError):
        await _record(hass, program)
    assert set((await _recorded(hass)).values()) == {None}
    assert aioclient_mock.call_count == 0
