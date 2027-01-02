"""Conversion of the channels to HLS, which the web browsers can play.

The stream component of Home Assistant is not used: it stops at the first audio
packet, which the Freebox often sends truncated, and it takes the first audio track,
which may be the audio description.

The video is encoded again: the one of the Freebox has no IDR picture, and the
browsers fail to decode it.
"""

import asyncio
import logging
import re
import secrets
import shlex
import shutil
import tempfile
from asyncio.subprocess import DEVNULL, PIPE, Process
from collections import defaultdict
from contextlib import suppress
from datetime import datetime, timedelta
from http import HTTPStatus
from pathlib import Path

from aiohttp import web
from homeassistant.components.ffmpeg import get_ffmpeg_manager
from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_interval

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

STREAM_URL = f"/api/{DOMAIN}/stream"
PLAYLIST = "index.m3u8"
PLAYLIST_TYPE = "application/vnd.apple.mpegurl"
# The only files served
FILE_NAME = re.compile(r"index\.m3u8|segment\d{1,10}\.ts")
# The segments are rewritten all the time: in memory, to spare the disk
MEMORY_DIR = Path("/dev/shm")
START_TIMEOUT = 30
STOP_TIMEOUT = 5
# With a single segment, the players stall right after the start
START_SEGMENTS = 2
# A stream stops when nobody reads it any more: packets of the Freebox get lost when
# several channels are converted. The players read the playlist every 2 seconds.
IDLE_TIMEOUT = 10
# The same when another channel starts: the viewer has probably left this one
SWITCH_TIMEOUT = 4
CHECK_INTERVAL = timedelta(seconds=2)
# The kernel lowers it to its own limit
UDP_BUFFER_SIZE = 4 * 1024 * 1024
MAX_ERRORS_LENGTH = 1000


def _arguments(source: str, directory: Path) -> list[str]:
    """Return the arguments of ffmpeg."""
    return [
        "-hide_banner",
        "-nostdin",
        "-nostats",
        # The formats of the channel, and the lost packets
        *("-loglevel", "info" if _LOGGER.isEnabledFor(logging.DEBUG) else "error"),
        *("-fflags", "+genpts+discardcorrupt"),
        # The Freebox refuses the other transports
        *("-rtsp_transport", "udp", "-buffer_size", str(UDP_BUFFER_SIZE)),
        *("-i", source),
        *("-map", "0:v:0"),
        # The players take the first track: it must not be the audio description
        *("-map", "0:a?"),
        *("-map", "-0:a:m:language:qad"),
        *("-vf", "yadif=deint=interlaced", "-pix_fmt", "yuv420p"),
        # Light for the processor; a segment starts at each forced key frame
        *("-c:v", "libx264", "-preset", "ultrafast", "-crf", "22"),
        *("-maxrate", "6M", "-bufsize", "6M"),
        *("-force_key_frames", "expr:gte(t,n_forced*2)"),
        # Any audio codec, and the lost packets are replaced by silence
        *("-c:a", "aac", "-ac", "2", "-b:a", "160k", "-af", "aresample=async=1"),
        *("-f", "hls", "-hls_time", "2", "-hls_list_size", "6"),
        *("-hls_flags", "delete_segments+omit_endlist+temp_file"),
        *("-hls_segment_filename", str(directory / "segment%d.ts")),
        str(directory / PLAYLIST),
    ]


def _is_ready(playlist: Path) -> bool:
    """Return True when there is enough video to start playing."""
    try:
        return playlist.read_text().count("#EXTINF") >= START_SEGMENTS
    except FileNotFoundError:
        return False


def _make_directory() -> Path:
    """Create the directory of a stream."""
    parent = MEMORY_DIR if MEMORY_DIR.is_dir() else None
    try:
        return Path(tempfile.mkdtemp(prefix=f"{DOMAIN}_", dir=parent))
    except OSError:
        return Path(tempfile.mkdtemp(prefix=f"{DOMAIN}_"))


class ChannelStream:
    """A channel being converted by ffmpeg."""

    def __init__(self, hass: HomeAssistant, source: str) -> None:
        """Initialize."""
        self.hass = hass
        self.source = source
        # In the URL, as the players do not authenticate their requests
        self.token = secrets.token_urlsafe(32)
        self._directory: Path | None = None
        self._process: Process | None = None
        self._errors = b""
        self._errors_task: asyncio.Task[None] | None = None
        self._last_access = 0.0
        self._read = False

    @property
    def url(self) -> str:
        """Return the URL of the playlist."""
        return f"{STREAM_URL}/{self.token}/{PLAYLIST}"

    @property
    def running(self) -> bool:
        """Return True while ffmpeg runs."""
        return self._process is not None and self._process.returncode is None

    def idle(self, timeout: float) -> bool:
        """Return True when nobody has read the stream for some seconds."""
        return self.hass.loop.time() - self._last_access > timeout

    @property
    def errors(self) -> str:
        """Return the last errors of ffmpeg."""
        return self._errors.decode(errors="replace").strip()

    def touch(self) -> None:
        """Note that the stream is read."""
        self._last_access = self.hass.loop.time()

    def log_request(self, name: str, found: bool) -> None:
        """Log the first file read, then only the missing ones."""
        if not self._read or not found:
            _LOGGER.debug(
                "%s: the player asks for %s%s",
                self.source,
                name,
                "" if found else ", which does not exist",
            )
        self._read = True

    def path(self, name: str) -> Path | None:
        """Return the path of a file of the stream, None if it is not one."""
        if self._directory is None or not FILE_NAME.fullmatch(name):
            return None
        return self._directory / name

    async def async_start(self) -> None:
        """Start ffmpeg, and wait for enough video to play."""
        self.touch()
        started = self.hass.loop.time()
        self._directory = await self.hass.async_add_executor_job(_make_directory)
        command = [
            get_ffmpeg_manager(self.hass).binary,
            *_arguments(self.source, self._directory),
        ]
        _LOGGER.debug("%s: starting %s", self.source, shlex.join(command))
        try:
            self._process = await asyncio.create_subprocess_exec(
                *command,
                stdin=DEVNULL,
                stdout=DEVNULL,
                stderr=PIPE,
            )
        except OSError as err:
            raise HomeAssistantError(f"Unable to run ffmpeg: {err}") from err
        self._errors_task = self.hass.async_create_background_task(
            self._read_errors(self._process), f"{DOMAIN} ffmpeg errors"
        )

        playlist = self._directory / PLAYLIST
        with suppress(TimeoutError):
            async with asyncio.timeout(START_TIMEOUT):
                while self.running:
                    if await self.hass.async_add_executor_job(_is_ready, playlist):
                        self.touch()
                        _LOGGER.debug(
                            "%s: ready after %.1f s",
                            self.source,
                            self.hass.loop.time() - started,
                        )
                        return
                    await asyncio.sleep(0.2)
                await self._errors_task
        _LOGGER.warning("No video received from %s: %s", self.source, self.errors)
        raise HomeAssistantError(
            "No video from the Freebox: Home Assistant must be able to receive its"
            " UDP packets"
        )

    async def _read_errors(self, process: Process) -> None:
        """Keep the last errors, and prevent ffmpeg from blocking on them."""
        assert process.stderr
        while data := await process.stderr.read(4096):
            self._errors = (self._errors + data)[-MAX_ERRORS_LENGTH:]
            # Not the files written, every 2 seconds
            if lines := [
                line
                for line in data.decode(errors="replace").splitlines()
                if line.strip() and "] Opening '" not in line
            ]:
                _LOGGER.debug("%s: ffmpeg: %s", self.source, "\n".join(lines))

    async def async_stop(self) -> None:
        """Stop ffmpeg and delete the files."""
        _LOGGER.debug("%s: stopping", self.source)
        if (process := self._process) and process.returncode is None:
            with suppress(ProcessLookupError):
                process.terminate()
            try:
                async with asyncio.timeout(STOP_TIMEOUT):
                    await process.wait()
            except TimeoutError:
                with suppress(ProcessLookupError):
                    process.kill()
                await process.wait()
        if self._errors_task:
            self._errors_task.cancel()
        if directory := self._directory:
            self._directory = None
            await self.hass.async_add_executor_job(shutil.rmtree, directory, True)


class ChannelPlayer:
    """Share the streams of the channels between their viewers."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self.hass = hass
        self._streams: dict[str, ChannelStream] = {}
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._unsubs: list[CALLBACK_TYPE] = []

    async def async_get_url(self, channel_id: str, source: str) -> str:
        """Return the URL of a channel, once it can be played."""
        async with self._locks[channel_id]:
            stream = self._streams.get(channel_id)
            if stream and stream.running and stream.source == source:
                stream.touch()
                return stream.url
            if stream:
                await self._async_stop(channel_id)

            await self._async_stop_idle(SWITCH_TIMEOUT)
            self._streams[channel_id] = stream = ChannelStream(self.hass, source)
            if not self._unsubs:
                self._unsubs = [
                    async_track_time_interval(
                        self.hass, self._async_check, CHECK_INTERVAL
                    ),
                    self.hass.bus.async_listen(
                        EVENT_HOMEASSISTANT_STOP, self._async_home_assistant_stop
                    ),
                ]
            try:
                await stream.async_start()
            except BaseException:
                # Also when the viewer gives up: ffmpeg must not be left behind
                await self._async_stop(channel_id)
                raise
            return stream.url

    def get_stream(self, token: str) -> ChannelStream | None:
        """Return the stream of a URL."""
        return next(
            (
                stream
                for stream in self._streams.values()
                if secrets.compare_digest(stream.token.encode(), token.encode())
            ),
            None,
        )

    async def _async_stop(self, channel_id: str) -> None:
        """Stop a stream."""
        if stream := self._streams.pop(channel_id, None):
            await stream.async_stop()

    async def _async_stop_idle(self, timeout: float) -> None:
        """Stop the streams which are not read any more, or have failed."""
        for channel_id, stream in list(self._streams.items()):
            if self._locks[channel_id].locked():
                continue
            if not stream.running:
                _LOGGER.warning("Stream %s ended: %s", stream.source, stream.errors)
            if stream.idle(timeout) or not stream.running:
                await self._async_stop(channel_id)

    async def _async_check(self, _now: datetime) -> None:
        """Watch the streams."""
        await self._async_stop_idle(IDLE_TIMEOUT)
        if not self._streams:
            self._unsubscribe()

    async def _async_home_assistant_stop(self, _event: Event) -> None:
        """Stop with Home Assistant."""
        await self.async_shutdown()

    def _unsubscribe(self) -> None:
        """Stop watching the streams."""
        while self._unsubs:
            self._unsubs.pop()()

    async def async_shutdown(self) -> None:
        """Stop all the streams."""
        self._unsubscribe()
        for channel_id in list(self._streams):
            await self._async_stop(channel_id)


class ChannelStreamView(HomeAssistantView):
    """Serve the converted channels."""

    url = f"{STREAM_URL}/{{token}}/{{name}}"
    name = f"api:{DOMAIN}:stream"
    # The players cannot authenticate: the URL holds a random token
    requires_auth = False

    async def get(
        self, request: web.Request, token: str, name: str
    ) -> web.StreamResponse:
        """Return the playlist or a segment."""
        hass = request.app[KEY_HASS]
        for entry in hass.config_entries.async_loaded_entries(DOMAIN):
            stream = entry.runtime_data.player.get_stream(token)
            if stream is None or (path := stream.path(name)) is None:
                continue
            stream.touch()
            found = await hass.async_add_executor_job(path.is_file)
            stream.log_request(name, found)
            if found:
                return web.FileResponse(
                    path,
                    headers={
                        "Cache-Control": "no-cache",
                        "Content-Type": PLAYLIST_TYPE
                        if name == PLAYLIST
                        else "video/mp2t",
                    },
                )
        return web.Response(status=HTTPStatus.NOT_FOUND)
