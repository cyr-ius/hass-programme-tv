"""Media source showing the TV channels and their programme guide."""

import asyncio

from homeassistant.components.camera import DynamicStreamSettings
from homeassistant.components.media_player import BrowseError, MediaClass, MediaType
from homeassistant.components.media_source import (
    BrowseMediaSource,
    MediaSource,
    MediaSourceItem,
    PlayMedia,
    Unresolvable,
)
from homeassistant.components.stream import (
    CONF_RTSP_TRANSPORT,
    FORMAT_CONTENT_TYPE,
    HLS_PROVIDER,
    SOURCE_TIMEOUT,
    Stream,
    create_stream,
)
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import DOMAIN, LOGO_URL
from .coordinator import ProgramTVUpdateCoordinator
from .epg import Channel, Program
from .stream_audio import expect_adts_audio


class FreeboxMediaSource(MediaSource):
    """Media source exposing the selected channels and their schedule.

    Identifiers: none for the channels list, `<channel>` for a channel and
    `<channel>/<start timestamp>` for a program.
    """

    name = "Programme TV"

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize media source."""
        super().__init__(DOMAIN)
        self.hass = hass
        # Kept to share a stream between its viewers; one stops when unused
        self._streams: dict[str, Stream] = {}

    @property
    def coordinator(self) -> ProgramTVUpdateCoordinator | None:
        """Return the coordinator, None if the integration is not loaded."""
        entries = self.hass.config_entries.async_loaded_entries(DOMAIN)
        return entries[0].runtime_data if entries else None

    async def async_resolve_media(self, item: MediaSourceItem) -> PlayMedia:
        """Resolve a channel, or a program being broadcast, to its stream."""
        if (coordinator := self.coordinator) is None:
            raise Unresolvable("Programme TV integration is not loaded")

        channel_id = item.identifier.partition("/")[0]
        bouquet = await coordinator.api.tv.get_tv_default_bouquet_channels()
        for channel in bouquet or []:
            if channel.get("uuid") == channel_id and channel.get("streams"):
                source = channel["streams"][0]["rtsp"]
                if item.target_media_player:
                    return PlayMedia(url=source, mime_type="application/sdp")
                return PlayMedia(
                    url=await self._async_hls_url(channel_id, source),
                    mime_type=FORMAT_CONTENT_TYPE[HLS_PROVIDER],
                )
        raise Unresolvable(f"No stream for {item.identifier}")

    async def _async_hls_url(self, channel_id: str, source: str) -> str:
        """Convert a stream to HLS, as browsers do not play RTSP."""
        expect_adts_audio(source)
        if (stream := self._streams.get(channel_id)) is None:
            stream = self._streams[channel_id] = create_stream(
                self.hass,
                source,
                # The Freebox refuses the other transports
                {CONF_RTSP_TRANSPORT: "udp"},
                DynamicStreamSettings(),
                f"{DOMAIN}.{channel_id}",
            )
        elif stream.source != source:
            stream.update_source(source)

        provider = stream.add_provider(HLS_PROVIDER)
        await stream.start()
        if provider.last_segment is None:
            try:
                async with asyncio.timeout(SOURCE_TIMEOUT):
                    await provider.recv()
            except TimeoutError:
                # The stream stops by itself, as nobody reads it
                pass
        if provider.last_segment is None:
            raise Unresolvable(
                "No video from the Freebox: Home Assistant must be able to receive its"
                " UDP packets. The logs of the stream component give the cause"
            )
        return stream.endpoint_url(HLS_PROVIDER)

    async def async_browse_media(self, item: MediaSourceItem) -> BrowseMediaSource:
        """Return the channels, or the schedule of a channel."""
        if (coordinator := self.coordinator) is None:
            raise BrowseError("Programme TV integration is not loaded")

        if not item.identifier:
            return BrowseMediaSource(
                domain=DOMAIN,
                identifier=None,
                title=self.name,
                media_class=MediaClass.DIRECTORY,
                media_content_type=MediaType.CHANNELS,
                # Only for its layout: a list with images, showing full titles
                children_media_class=MediaClass.MUSIC,
                can_play=False,
                can_expand=True,
                children=[
                    self._browse_channel(channel)
                    for channel in coordinator.data.values()
                ],
            )

        if (channel := coordinator.data.get(item.identifier)) is None:
            raise BrowseError(f"Unknown channel {item.identifier}")
        node = self._browse_channel(channel)
        node.title = channel.name
        # Only for its layout: a plain list, in chronological order
        node.children_media_class = MediaClass.TRACK
        node.children = [
            self._browse_program(channel, program)
            for program in channel.programs
            if program.end > dt_util.utcnow()
        ]
        return node

    def _browse_channel(self, channel: Channel) -> BrowseMediaSource:
        """Return a channel, titled with the program being broadcast."""
        program = channel.current_program(dt_util.utcnow())
        return BrowseMediaSource(
            domain=DOMAIN,
            identifier=channel.id,
            title=f"{channel.name} – {program.title}" if program else channel.name,
            media_class=MediaClass.CHANNEL,
            media_content_type=MediaType.CHANNEL,
            thumbnail=f"{LOGO_URL}/{channel.id}" if channel.logo_path else None,
            can_play=True,
            can_expand=True,
        )

    def _browse_program(self, channel: Channel, program: Program) -> BrowseMediaSource:
        """Return a program; only the one being broadcast can be played."""
        start = dt_util.as_local(program.start)
        day = "" if start.date() == dt_util.now().date() else f"{start:%d/%m} "
        title = f"{day}{start:%H:%M} – {program.title}"
        if program.subtitle:
            title += f" : {program.subtitle}"
        return BrowseMediaSource(
            domain=DOMAIN,
            identifier=f"{channel.id}/{int(program.start.timestamp())}",
            title=title,
            media_class=MediaClass.TV_SHOW,
            media_content_type=MediaType.TVSHOW,
            can_play=program.is_live(dt_util.utcnow()),
            can_expand=False,
        )


async def async_get_media_source(hass: HomeAssistant) -> FreeboxMediaSource:
    """Set up the Programme TV media source."""
    return FreeboxMediaSource(hass)
