"""Client of Free TV (formerly OQEE), which records the programs in the cloud.

This API is the one of the Free TV web application. It is not documented, and may
change without notice. Free recognizes the subscriber by the IP address: there is
no password, but the requests must go out through the Freebox.
"""

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from http import HTTPStatus
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)

BASE_URL = "https://api.oqee.net"
TIMEOUT = ClientTimeout(total=20)
# The guide of a channel is served by slots of 6 hours, aligned on the Unix epoch
SLOT_SECONDS = 6 * 3600
MAX_ERROR_LENGTH = 200
FREEBOX_UUID = re.compile(r"uuid-webtv-(\d+)")
# What an unexpected answer raises when it is read
UNEXPECTED = (
    AttributeError,
    IndexError,
    KeyError,
    OverflowError,
    TypeError,
    ValueError,
)


class FreeTvError(Exception):
    """Free TV is unreachable, or refused a request.

    The message is shown to the user: it never holds a token.
    """


@dataclass(frozen=True, slots=True)
class Recording:
    """A recording of Free TV, scheduled or not."""

    id: str
    channel_id: int
    start: datetime
    # With the margins, as counted in the quota
    total_duration: timedelta
    upcoming: bool


@dataclass(frozen=True, slots=True)
class Quota:
    """Recording time of the subscriber."""

    used: timedelta
    limit: timedelta


class FreeTvClient:
    """Free TV client, keeping the session tokens in memory only."""

    def __init__(self, session: ClientSession) -> None:
        """Initialize."""
        self._session = session
        self._tokens: dict[str, str] | None = None
        self._channels: dict[int, int] = {}

    async def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        """Return the status and the content of an answer."""
        try:
            # The tokens must not follow a redirection to another host
            async with self._session.request(
                method,
                f"{BASE_URL}{path}",
                json=body,
                headers={"X-Oqee-Platform": "web", **(headers or {})},
                timeout=TIMEOUT,
                allow_redirects=False,
            ) as response:
                status = response.status
                content = await response.json(content_type=None)
                # Neither the content nor the headers: they hold the tokens
                _LOGGER.debug("%s %s: HTTP %s", method, path, status)
        except (ClientError, TimeoutError) as err:
            raise FreeTvError(type(err).__name__) from err
        except ValueError:
            raise FreeTvError(f"HTTP {status}") from None
        if not isinstance(content, dict):
            raise FreeTvError(f"HTTP {status}")
        return status, content

    @staticmethod
    def _result(status: int, content: dict[str, Any]) -> Any:
        """Return the result of an answer, or raise the error it holds."""
        if content.get("success"):
            return content.get("result")
        error = content.get("error")
        if isinstance(error, dict):
            error = error.get("msg") or error.get("code")
        raise FreeTvError(str(error or f"HTTP {status}")[:MAX_ERROR_LENGTH])

    async def _login(self) -> dict[str, str]:
        """Open a session, and return its headers."""
        login = self._result(
            *await self._request("POST", "/api/v5/user/login", {"type": "ip"})
        )
        try:
            tokens = {
                "Authorization": f"Bearer {login['token']}",
                "X-Oqee-Profile": str(login["profiles"][0]["id"]),
            }
            rights = self._result(
                *await self._request(
                    "GET", "/api/v3/user/rights_proxad", headers=tokens
                )
            )
            return {**tokens, "X-Fbx-Rights-Token": str(rights["token"])}
        except UNEXPECTED:
            raise FreeTvError("Unexpected login answer") from None

    async def _call(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> Any:
        """Send an authenticated request, with a new session if it expired."""
        renewed = self._tokens is None
        if self._tokens is None:
            self._tokens = await self._login()
        status, content = await self._request(method, path, body, self._tokens)
        if not renewed and status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
            self._tokens = await self._login()
            status, content = await self._request(method, path, body, self._tokens)
        try:
            return self._result(status, content)
        except FreeTvError:
            # The expiry may be told in another way: start afresh next time
            self._tokens = None
            raise

    async def async_load_channels(self) -> None:
        """Load the channels, once: their identifiers are not those of the Freebox."""
        if self._channels:
            return
        result = await self._call("GET", "/api/v7/service_plan")
        try:
            self._channels = {
                int(channel["freebox_id"]): int(channel["id"])
                for channel in result["channels"].values()
                if channel.get("freebox_id")
            }
        except UNEXPECTED:
            raise FreeTvError("Unexpected channels") from None

    def channel_id(self, freebox_uuid: str) -> int | None:
        """Return the Free TV identifier of a Freebox channel, None if unknown."""
        match = FREEBOX_UUID.fullmatch(freebox_uuid)
        return self._channels.get(int(match[1])) if match else None

    async def async_find_broadcast(
        self, channel_id: int, start: datetime
    ) -> int | None:
        """Return the identifier of the broadcast starting at this time."""
        timestamp = int(start.timestamp())
        slot = timestamp // SLOT_SECONDS * SLOT_SECONDS
        result = await self._call("GET", f"/api/v1/epg/by_channel/{channel_id}/{slot}")
        try:
            return next(
                (
                    int(entry["live"]["id"])
                    for entry in result["entries"]
                    if "live" in entry and entry["live"]["start"] == timestamp
                ),
                None,
            )
        except UNEXPECTED:
            raise FreeTvError("Unexpected guide") from None

    async def async_get_recordings(self) -> list[Recording]:
        """Return all the recordings, scheduled or not."""
        result = await self._call("GET", "/api/v4/user/npvr/records")
        try:
            return [
                Recording(
                    id=str(record["id"]),
                    channel_id=int(record["channel_id"]),
                    start=dt_util.utc_from_timestamp(record["start_time"]),
                    total_duration=timedelta(
                        seconds=record["duration"]
                        + record["margin_before"]
                        + record["margin_after"]
                    ),
                    upcoming=section["key"] == "incoming",
                )
                for section in result["records"]
                for entry in section.get("entries") or []
                for record in [entry["record"]]
            ]
        except UNEXPECTED:
            raise FreeTvError("Unexpected recordings") from None

    async def async_get_quota(self) -> Quota:
        """Return the recording time used and allowed."""
        result = await self._call("GET", "/api/v1/user/npvr/quota")
        try:
            return Quota(
                used=timedelta(seconds=result["current_use"]),
                limit=timedelta(seconds=result["limit"]),
            )
        except UNEXPECTED:
            raise FreeTvError("Unexpected quota") from None

    async def async_record(
        self, broadcast_id: int, margin_before: timedelta, margin_after: timedelta
    ) -> None:
        """Schedule the recording of a broadcast."""
        await self._call(
            "POST",
            "/api/v4/user/npvr/records",
            {
                "diffusion_id": broadcast_id,
                "margin_before": int(margin_before.total_seconds()),
                "margin_after": int(margin_after.total_seconds()),
            },
        )

    async def async_delete(self, recording_ids: list[str]) -> None:
        """Delete recordings."""
        await self._call(
            "POST", "/api/v1/user/npvr/records/delete", {"record_ids": recording_ids}
        )
