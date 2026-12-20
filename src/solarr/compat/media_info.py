"""Upstream's ``mediaInfo`` object from stored ffprobe facts (ADR-0070 Decision 5).

``MediaInfoResourceMapper.ToResource`` and ``MediaInfoFormatter`` (Sonarr and
Radarr ``develop``), restated over :class:`MediaFacts`. The two surfaces
differ in three places, all kept: Radarr does not name VVC, leaves out an
audio stream that states no language where Sonarr says ``und``, and counts a
run time's whole hours where Sonarr's wrap at a day.
"""

from __future__ import annotations

from solarr.media_info import (
    MediaFacts,
    audio_channels,
    audio_codec,
    dynamic_range,
    dynamic_range_type,
    video_codec,
)

__all__ = ["audio_codec", "media_info_resource", "video_codec"]


def _number(value: float) -> float | int:
    # A C# decimal keeps the scale it was made with: a whole frame rate from
    # a double serializes without a fraction.
    rounded = round(value, 3)
    return int(rounded) if rounded.is_integer() else rounded


def _run_time(seconds: float, *, whole_hours: bool) -> str:
    total = int(seconds)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if not whole_hours:
        hours %= 24  # Sonarr formats TimeSpan.Hours, the hours within a day
    if hours > 0:
        return f"{hours}:{minutes:02}:{secs:02}"
    return f"{minutes}:{secs:02}"


def _audio_languages(facts: MediaFacts, *, radarr: bool) -> str:
    if radarr:
        return "/".join(track.language for track in facts.audio if track.language.strip())
    return "/".join(track.language.strip() and track.language or "und" for track in facts.audio)


def media_info_resource(facts: MediaFacts, scene_name: str, *, surface: str) -> dict[str, object]:
    """The ``mediaInfo`` object of an episode or movie file, in upstream's key order."""

    radarr = surface == "radarr"
    primary = facts.audio[0] if facts.audio else None
    video = facts.video
    hdr = video.hdr if video is not None else "none"
    return {
        "audioBitrate": primary.bitrate if primary is not None else 0,
        "audioChannels": audio_channels(primary),
        "audioCodec": audio_codec(primary),
        "audioLanguages": _audio_languages(facts, radarr=radarr),
        "audioStreamCount": len(facts.audio),
        "videoBitDepth": video.bit_depth if video is not None else 8,
        "videoBitrate": video.bitrate if video is not None else 0,
        "videoCodec": video_codec(facts, scene_name, names_vvc=not radarr),
        "videoFps": _number(video.fps) if video is not None else 0,
        "videoDynamicRange": dynamic_range(hdr),
        "videoDynamicRangeType": dynamic_range_type(hdr),
        "resolution": f"{video.width}x{video.height}" if video is not None else "0x0",
        "runTime": _run_time(facts.duration_seconds, whole_hours=radarr),
        "scanType": video.scan_type if video is not None else "Progressive",
        "subtitles": "/".join(track.language for track in facts.subtitles),
    }
