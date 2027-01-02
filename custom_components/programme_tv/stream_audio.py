"""Workaround for the audio of the Freebox streams in the stream component.

The Freebox sends AAC audio with ADTS headers, to be removed for HLS. Home
Assistant only does it when it finds audio in the first 20 packets. When the audio
of a channel comes later, the conversion fails with "Error muxing stream (Operation
not permitted)" and there is no video at all.
"""

import logging
from collections.abc import Iterator
from typing import Any

from homeassistant.components.stream import worker

_LOGGER = logging.getLogger(__name__)

ADTS_FILTER = "aac_adtstoasc"
DETECTION = "get_audio_bitstream_filter"

# Sources known to send ADTS headers: the other streams, such as the cameras, keep
# the detection of Home Assistant
_sources: set[str] = set()


def expect_adts_audio(source: str) -> None:
    """Convert the AAC audio of a source, without waiting for its first packet."""
    _sources.add(source)
    detect = getattr(worker, DETECTION, None)
    if detect is None:
        _LOGGER.debug("The stream component changed: audio left to Home Assistant")
        return
    if getattr(detect, "programme_tv", False):
        return

    def _get_filter(packets: Iterator[Any], audio_stream: Any) -> str | None:
        """Return the filter of the audio stream."""
        if (
            audio_stream
            and audio_stream.container.name in _sources
            and audio_stream.codec_context.name == "aac"
        ):
            return ADTS_FILTER
        return detect(packets, audio_stream)

    _get_filter.programme_tv = True
    setattr(worker, DETECTION, _get_filter)
