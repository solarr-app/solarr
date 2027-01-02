"""What is inside a managed file, as ffprobe reads it (ADR-0070).

The reading follows upstream's ``VideoFileInfoReader`` (both upstreams'
``develop``, MediaFiles/MediaInfo), which reads ffprobe through FFMpegCore:
the same streams are chosen, the same fallbacks taken and the same HDR rules
applied, so the compat ``mediaInfo`` formatter reads what upstream's would.
Nothing here knows a media kind.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import shutil
import subprocess
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import asdict, dataclass
from pathlib import Path
from threading import Event
from time import monotonic
from typing import Any, cast

from solarr.quality.languages import original_language

__all__ = [
    "FFPROBE_ENVIRONMENT",
    "MEDIA_INFO_REVISION",
    "VIDEO_SUFFIXES",
    "AudioTrack",
    "FfprobeReader",
    "MediaFacts",
    "SubtitleTrack",
    "UnreadableVideo",
    "VideoTrack",
    "audio_channels",
    "audio_codec",
    "dynamic_range",
    "dynamic_range_type",
    "find_ffprobe",
    "read_probe",
    "video_codec",
]

logger = logging.getLogger(__name__)

#: What the completed-download and the reviewed import both treat as video:
#: upstream's MediaFileExtensions (develop branch,
#: MediaFiles/MediaFileExtensions.cs) without its playlists and streams (.m3u,
#: .strm, .wpl, .asx), DVD metadata (.ifo) and generic binaries (.bin, .dat),
#: none of which is the video an import should place.
VIDEO_SUFFIXES = frozenset(
    {
        ".3gp", ".asf", ".avc", ".avi", ".bivx", ".divx", ".dv", ".dvr-ms",
        ".fli", ".flv", ".img", ".iso", ".m2ts", ".m2v", ".m4v", ".mkv", ".mov",
        ".mp4", ".mpeg", ".mpg", ".nrg", ".nsv", ".nuv", ".ogm", ".ogv", ".pva",
        ".qt", ".rm", ".rmvb", ".svq3", ".ts", ".ty", ".viv", ".vob", ".vp3",
        ".webm", ".wmv", ".wtv", ".xvid",
    }
)  # fmt: skip

#: Names the ffprobe to run; unset, ``ffprobe`` on ``PATH``.
FFPROBE_ENVIRONMENT = "SOLARR_FFPROBE"
#: Raised when what is stored changes shape, so older rows are read again
#: (upstream's ``CURRENT_MEDIA_INFO_SCHEMA_REVISION``).
MEDIA_INFO_REVISION = 3
#: Seconds all of one file's ffprobe runs may take together. Upstream sets
#: none; this one only bounds a probe that never ends, since a shutdown
#: cancels a running probe on its own. The deeper probe reads up to 150 MB,
#: which a remote mount can take minutes over.
PROBE_TIMEOUT = 300.0
#: How long a killed ffprobe is waited for before it is left to the system:
#: one stuck in uninterruptible I/O never exits, and must not hold the reader.
_REAP_TIMEOUT = 5.0

_PQ = ("smpte2084",)
_HLG = ("arib-std-b67",)
_DOVI = "DOVI configuration record"
_HDR10_PLUS = "HDR Dynamic Metadata SMPTE2094-40 (HDR10+)"
_MASTERING = "Mastering display metadata"
_LIGHT_LEVEL = "Content light level metadata"
_COVER_ART = frozenset({"mjpeg", "png"})
_INTERLACED = frozenset({"tt", "bb", "tb", "bt"})
#: The only tags kept of an audio file, as ffprobe names them once their case
#: is folded: it maps ID3 frames, MP4 atoms and Vorbis comments to these.
_TAG_NAMES = (
    "title", "artist", "album", "album_artist", "composer", "genre", "date",
    "disc", "track", "asin", "isbn", "publisher", "comment", "track_total", "disc_total",
    "language",
)  # fmt: skip
_TAG_ALIASES = {
    "audible_asin": "asin",
    "cdek": "asin",
    "tracktotal": "track_total",
    "totaltracks": "track_total",
    "disctotal": "disc_total",
    "totaldiscs": "disc_total",
    "lang": "language",
    "tlan": "language",
}
#: Characters kept of one tag value: room for any title or list of authors and
#: the start of a long description, while a hostile file cannot swell its row.
_TAG_LIMIT = 1024
_PIXEL_DEPTH_RE = re.compile(r"p(\d+)(?:le|be)?$")
_DURATION_RE = re.compile(r"^(\d+):(\d{2}):(\d{2}(?:\.\d+)?)$")

type Json = Mapping[str, object]


@dataclass(frozen=True, slots=True)
class VideoTrack:
    codec: str
    codec_tag: str = ""
    profile: str = ""
    width: int = 0
    height: int = 0
    bit_depth: int = 8
    fps: float = 0.0
    bitrate: int = 0
    scan_type: str = "Progressive"
    #: One of ``none``, ``pq10``, ``hdr10``, ``hdr10-plus``, ``hlg10``,
    #: ``dolby-vision``, ``dolby-vision-hdr10``, ``dolby-vision-hdr10-plus``,
    #: ``dolby-vision-hlg`` or ``dolby-vision-sdr`` (upstream's ``HdrFormat``).
    hdr: str = "none"
    #: The stream states a ``stereo_mode`` (upstream's ``VideoMultiViewCount`` of 2).
    stereo: bool = False


@dataclass(frozen=True, slots=True)
class AudioTrack:
    codec: str
    codec_tag: str = ""
    profile: str = ""
    channels: int = 0
    channel_layout: str = ""
    bitrate: int = 0
    #: ISO 639-2 as the container states it; empty when it states none
    #: (one upstream then says ``und``, the other leaves the stream out).
    language: str = ""
    title: str = ""


@dataclass(frozen=True, slots=True)
class SubtitleTrack:
    codec: str
    language: str
    title: str = ""
    forced: bool = False
    hearing_impaired: bool = False


@dataclass(frozen=True, slots=True)
class MediaFacts:
    container: str
    #: Upstream's run time: the video stream's, else the first audio's, else
    #: the container's.
    duration_seconds: float
    video: VideoTrack | None
    audio: tuple[AudioTrack, ...] = ()
    #: Only streams that state a language, as upstream keeps them.
    subtitles: tuple[SubtitleTrack, ...] = ()
    #: ``(name, value)`` for each of ``_TAG_NAMES`` the file states, from the
    #: container, else in an Ogg audio file from its first audio stream. A
    #: reading stored before tags were kept has none.
    tags: tuple[tuple[str, str], ...] = ()
    #: Number of chapters reported by ffprobe (``-show_chapters``).
    chapters: int = 0

    def to_json(self) -> str:
        return json.dumps(asdict(self), sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> MediaFacts:
        data = cast(dict[str, Any], json.loads(text))
        video = data.get("video")
        return cls(
            str(data["container"]),
            float(data["duration_seconds"]),
            VideoTrack(**video) if isinstance(video, dict) else None,
            tuple(AudioTrack(**track) for track in data.get("audio", [])),
            tuple(SubtitleTrack(**track) for track in data.get("subtitles", [])),
            tuple((name, value) for name, value in data.get("tags", [])),
            data.get("chapters", 0),
        )

    @classmethod
    def from_stored(cls, text: str | None) -> MediaFacts | None:
        """Ignore one damaged stored reading without breaking its whole list."""
        if text is None:
            return None
        try:
            facts = cls.from_json(text)
            if not isinstance(facts.container, str) or not math.isfinite(facts.duration_seconds):
                return None
            if type(facts.chapters) is not int or facts.chapters < 0:
                return None
            for track, template in (
                *(([(facts.video, VideoTrack(""))]) if facts.video is not None else []),
                *((track, AudioTrack("")) for track in facts.audio),
                *((track, SubtitleTrack("", "")) for track in facts.subtitles),
            ):
                values = asdict(track)
                for key, default in asdict(template).items():
                    value = values[key]
                    if isinstance(default, float):
                        if not isinstance(value, (int, float)) or not math.isfinite(value):
                            return None
                    elif type(value) is not type(default):
                        return None
            if not all(isinstance(text, str) for tag in facts.tags for text in tag):
                return None
            return facts
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            logger.warning("ignoring corrupt stored media facts")
            return None


def find_ffprobe(environment: Mapping[str, str] | None = None) -> str | None:
    """The ffprobe to run: ``SOLARR_FFPROBE``, else ``ffprobe`` on ``PATH``."""

    values = os.environ if environment is None else environment
    configured = values.get(FFPROBE_ENVIRONMENT, "").strip()
    if configured:
        return shutil.which(configured)
    return shutil.which("ffprobe")


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _int(value: object) -> int:
    try:
        return int(cast(str, value))
    except (TypeError, ValueError):
        return 0


def _tags(stream: Json) -> Mapping[str, object]:
    tags = stream.get("tags")
    return cast(Mapping[str, object], tags) if isinstance(tags, Mapping) else {}


def _tag(stream: Json, name: str) -> str:
    """A stream tag, matched without case: mkvmerge writes ``BPS``, others ``bps``."""

    for key, value in _tags(stream).items():
        if key.casefold() == name.casefold():
            return _text(value)
    return ""


def _tag_value(value: object) -> str:
    """One line of bounded text from a value an untrusted file states."""

    if not isinstance(value, str):
        return ""
    # Cut before walking it: a value can be megabytes long.
    line = "".join(
        " " if unicodedata.category(character) in ("Cc", "Cs", "Zl", "Zp") else character
        for character in value.lstrip()[:_TAG_LIMIT]
    )
    return line.strip()


def _iso639_2_language(stated: str) -> str:
    """Normalize a container language tag to ISO 639-2/T, or empty when unknown."""

    language = original_language(stated)
    return "" if language is None or language.iso639_2 is None else language.iso639_2


def _kept_tags(*sections: Json) -> tuple[tuple[str, str], ...]:
    """The listed tags; the first section to state one wins.

    Within a section, a canonical tag name takes precedence over an alias.
    """

    found: dict[str, str] = {}
    for section in sections:
        aliases: list[tuple[str, object]] = []
        for key, value in _tags(section).items():
            raw = key.casefold()
            if raw in _TAG_NAMES:
                if raw not in found and (text := _tag_value(value)):
                    found[raw] = text
            elif (name := _TAG_ALIASES.get(raw)) is not None:
                aliases.append((name, value))
        for name, value in aliases:
            if name not in found and (text := _tag_value(value)):
                found[name] = text
    return tuple((name, found[name]) for name in _TAG_NAMES if name in found)


def _ratio(value: object) -> float:
    numerator, _, denominator = _text(value).partition("/")
    try:
        top = float(numerator)
        bottom = float(denominator) if denominator else 1.0
    except ValueError:
        return 0.0
    return top / bottom if bottom else 0.0


def _seconds(value: object) -> float:
    text = _text(value)
    match = _DURATION_RE.match(text)
    if match is not None:
        hours, minutes, seconds = match.groups()
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    try:
        return float(text)
    except ValueError:
        return 0.0


def _duration(stream: Json | None) -> float:
    """A stream's duration: its own, else the ``DURATION`` tag Matroska sets."""

    if stream is None:
        return 0.0
    return _seconds(stream.get("duration")) or _seconds(_tag(stream, "DURATION"))


def _bitrate(stream: Json | None) -> int:
    if stream is None:
        return 0
    stated = _int(stream.get("bit_rate"))
    return stated if stated > 0 else _int(_tag(stream, "BPS"))


def _bit_depth(stream: Json) -> int:
    """The pixel format's component depth (``yuv420p10le`` is 10), as
    FFMpegCore's pixel format table gives it; 8 when the name states none."""

    match = _PIXEL_DEPTH_RE.search(_text(stream.get("pix_fmt")))
    depth = int(match.group(1)) if match is not None else _int(stream.get("bits_per_raw_sample"))
    return depth if depth in (9, 10, 12, 14, 16) else 8


def _side_data(entries: object) -> list[Json]:
    if not isinstance(entries, list):
        return []
    return [cast(Json, entry) for entry in cast(list[object], entries) if isinstance(entry, dict)]


def _find(side_data: Sequence[Json], name: str) -> Json | None:
    folded = name.casefold()
    return next(
        (entry for entry in side_data if _text(entry.get("side_data_type")).casefold() == folded),
        None,
    )


def hdr_format(bit_depth: int, primaries: str, transfer: str, side_data: Sequence[Json]) -> str:
    """Upstream's ``VideoFileInfoReader.GetHdrFormat``."""

    if bit_depth < 10:
        return "none"
    dovi = _find(side_data, _DOVI)
    if dovi is not None:
        plus = _find(side_data, _HDR10_PLUS) is not None
        compatibility = _int(dovi.get("dv_bl_signal_compatibility_id"))
        if compatibility in (1, 6):
            return "dolby-vision-hdr10-plus" if plus else "dolby-vision-hdr10"
        return {2: "dolby-vision-sdr", 4: "dolby-vision-hlg"}.get(compatibility, "dolby-vision")
    if primaries != "bt2020" or transfer not in (*_PQ, *_HLG):
        return "none"
    if transfer in _HLG:
        return "hlg10"
    if _find(side_data, _HDR10_PLUS) is not None:
        return "hdr10-plus"
    if _find(side_data, _MASTERING) is not None or _find(side_data, _LIGHT_LEVEL) is not None:
        return "hdr10"
    return "pq10"


def _streams(document: Json, kind: str) -> list[Json]:
    streams = document.get("streams")
    if not isinstance(streams, list):
        return []
    chosen = [
        cast(Json, stream)
        for stream in cast(list[object], streams)
        if isinstance(stream, dict) and stream.get("codec_type") == kind
    ]
    return sorted(chosen, key=lambda stream: _int(stream.get("index")))


def primary_video(document: Json) -> Json | None:
    """The first video stream that is not cover art (upstream's choice).

    An attached picture is never video, even when it is the only video stream:
    an audio file with a cover has none. Among several others, upstream passes
    over ``mjpeg``/``png`` as unflagged cover art; a lone one is footage.
    """

    videos = [stream for stream in _streams(document, "video") if not _flag(stream, "attached_pic")]
    if len(videos) <= 1:
        return videos[0] if videos else None
    return next(
        (stream for stream in videos if _text(stream.get("codec_name")) not in _COVER_ART),
        videos[0],
    )


def needs_deeper_probe(document: Json) -> bool:
    """Upstream probes again, further into the file, when the first audio
    stream has no channel layout."""

    audio = _streams(document, "audio")
    return not audio or not _text(audio[0].get("channel_layout"))


def needs_frame(document: Json) -> int | None:
    """The position among video streams of the one whose first frame upstream
    reads for its side data (a PQ transfer), or None."""

    video = primary_video(document)
    if video is None or _text(video.get("color_transfer")) not in _PQ:
        return None
    videos = _streams(document, "video")
    return next((position for position, stream in enumerate(videos) if stream is video), 0)


def _title(stream: Json) -> str:
    return _tag(stream, "title") or _tag(stream, "name")


def _flag(stream: Json, name: str) -> bool:
    disposition = stream.get("disposition")
    if not isinstance(disposition, Mapping):
        return False
    return _int(cast(Mapping[str, object], disposition).get(name)) == 1


def read_probe(document: Json, frame: Json | None = None) -> MediaFacts:
    """The facts in one ``ffprobe -show_format -show_streams`` document.

    ``frame`` is the ``-show_frames`` document of the primary video's first
    frame, when :func:`needs_frame` asked for it.
    """

    section = document.get("format")
    format_section: Json = cast(Json, section) if isinstance(section, Mapping) else {}
    container = _text(format_section.get("format_name"))
    video_stream = primary_video(document)
    audio_streams = _streams(document, "audio")
    video: VideoTrack | None = None
    if video_stream is not None:
        primaries = _text(video_stream.get("color_primaries"))
        transfer = _text(video_stream.get("color_transfer"))
        depth = _bit_depth(video_stream)
        frames = _side_data(frame.get("frames") if frame is not None else None)
        side_data = _side_data(video_stream.get("side_data_list")) + (
            _side_data(frames[0].get("side_data_list")) if frames else []
        )
        video = VideoTrack(
            _text(video_stream.get("codec_name")),
            _text(video_stream.get("codec_tag_string")),
            _text(video_stream.get("profile")),
            _int(video_stream.get("width")),
            _int(video_stream.get("height")),
            depth,
            _ratio(video_stream.get("r_frame_rate")),
            _bitrate(video_stream),
            "Interlaced"
            if _text(video_stream.get("field_order")) in _INTERLACED
            else "Progressive",
            hdr_format(depth, primaries, transfer, side_data),
            any(key.casefold() == "stereo_mode" for key in _tags(video_stream)),
        )
    general = _seconds(format_section.get("duration"))
    duration = (
        _duration(video_stream) or _duration(audio_streams[0] if audio_streams else None) or general
    )
    # Ogg (Vorbis, Opus) keeps a file's comments on its stream. Elsewhere a
    # stream's tags name the track ("Commentary"), not the file.
    stream_comments = audio_streams[:1] if container == "ogg" and video_stream is None else []
    tags = _kept_tags(format_section, *stream_comments)
    # Audio-only containers (notably Audible/M4B files) often leave the MP4
    # stream header language as ``und`` or unset while declaring the book's
    # language in a container tag. Inherit that only when there is no video
    # stream, so multi-track video audio is never mislabeled.
    fallback_language = _iso639_2_language(dict(tags).get("language", "")) if video is None else ""
    audio = tuple(
        AudioTrack(
            _text(stream.get("codec_name")),
            _text(stream.get("codec_tag_string")),
            _text(stream.get("profile")),
            _int(stream.get("channels")),
            _text(stream.get("channel_layout")),
            _bitrate(stream),
            (
                fallback_language
                if fallback_language and stream_language.casefold() in ("", "und")
                else stream_language
            ),
            _title(stream),
        )
        for stream in audio_streams
        for stream_language in (_tag(stream, "language"),)
    )
    subtitles = tuple(
        SubtitleTrack(
            _text(stream.get("codec_name")),
            _tag(stream, "language"),
            _title(stream),
            _flag(stream, "forced"),
            _flag(stream, "hearing_impaired"),
        )
        for stream in _streams(document, "subtitle")
        if _tag(stream, "language")
    )
    raw_chapters = document.get("chapters")
    chapters = (
        sum(1 for entry in cast(list[object], raw_chapters) if isinstance(entry, dict))
        if isinstance(raw_chapters, list)
        else 0
    )
    return MediaFacts(container, duration, video, audio, subtitles, tags, chapters)


class UnreadableVideo(ValueError):
    """ffprobe read the file and found no media in it."""


#: What ffprobe says of a file it could read but found no media in
#: (``AVERROR_INVALIDDATA``). It names a disk, permission or path error otherwise.
_INVALID_DATA = "Invalid data found when processing input"
_SILENT_EXIT_RE = re.compile(r"^ffprobe exited \d+$")
#: Maximum unique stderr lines kept when ffprobe exits non-zero.
_MAX_STDERR_LINES = 5


class _SilentProbeError(ValueError):
    """ffprobe exited non-zero without writing anything to stderr."""


class _DiagnosticProbeError(ValueError):
    """Failure captured from the ``-v warning`` retry, never promoted to ``UnreadableVideo``."""


def _stderr_message(stderr: str) -> str:
    """Distill ffprobe stderr into a concise diagnostic message.

    Classifies ``Invalid data found when processing input`` from the original
    final non-empty line before deduplicating, so :meth:`FfprobeReader.read`
    never drops or fabricates an ``UnreadableVideo`` match while warning-level
    lines remain visible.
    """

    raw = [line.strip() for line in stderr.splitlines() if line.strip()]
    if not raw:
        return ""
    if raw[-1].endswith(_INVALID_DATA):
        return raw[-1]
    lines = list(dict.fromkeys(raw))
    if len(lines) > _MAX_STDERR_LINES:
        lines = lines[:2] + lines[-(_MAX_STDERR_LINES - 2) :]
    joined = "; ".join(lines)
    if joined.endswith(_INVALID_DATA):
        return f"{joined}; {raw[-1]}"
    return joined


#: How much of each end of a file is read to tell a disk error from bad data.
_ENDS_BYTES = 1024 * 1024


def _read_ends(path: Path) -> None:
    """Read a file's start and end, raising the ``OSError`` a bad disk gives.

    ffprobe reports a header it failed to read as invalid data too.
    """

    with open(path, "rb") as file:
        file.read(_ENDS_BYTES)
        file.seek(max(0, os.fstat(file.fileno()).st_size - _ENDS_BYTES))
        file.read(_ENDS_BYTES)


type Runner = Callable[[Sequence[str], float], str]


def _run(arguments: Sequence[str], timeout: float, stop: Event) -> str:
    # Not ``with Popen``: leaving that block waits for the process without a
    # bound, which a probe stuck on a hung mount would never end.
    process = subprocess.Popen(
        list(arguments), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    deadline = monotonic() + timeout
    try:
        while True:
            if stop.is_set():
                raise InterruptedError("file analysis stopped")
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(arguments, timeout)
            try:
                stdout, stderr = process.communicate(timeout=min(0.1, remaining))
                break
            except subprocess.TimeoutExpired:
                continue
    except BaseException:
        process.kill()
        with suppress(subprocess.TimeoutExpired):
            process.communicate(timeout=_REAP_TIMEOUT)
        raise
    if process.returncode != 0:
        message = _stderr_message(stderr)
        if not message:
            if process.returncode > 0:
                raise _SilentProbeError(f"ffprobe exited {process.returncode}")
            raise ValueError(f"ffprobe exited {process.returncode}")
        raise ValueError(message)
    return stdout


class FfprobeReader:
    """Runs ffprobe on one file the way upstream's reader does."""

    def __init__(
        self,
        ffprobe: str,
        *,
        run: Runner | None = None,
        timeout: float = PROBE_TIMEOUT,
        stop: Event | None = None,
    ) -> None:
        self._ffprobe = ffprobe
        self._stop = stop if stop is not None else Event()
        self._run = run
        self._timeout = timeout

    def _command(self, verbosity: str, path: Path, options: tuple[str, ...]) -> tuple[str, ...]:
        return (
            self._ffprobe,
            "-v",
            verbosity,
            "-print_format",
            "json",
            *options,
            "--",
            str(path),
        )

    def _document(self, path: Path, *options: str) -> Json:
        if self._stop.is_set():
            raise InterruptedError("file analysis stopped")
        run = self._run or (lambda arguments, timeout: _run(arguments, timeout, self._stop))
        try:
            output = run(
                self._command("error", path, options),
                max(0.001, self._deadline - monotonic()),
            )
        except ValueError as error:
            # Some FFmpeg builds emit codec-open failures only at warning level
            # and exit non-zero with empty stderr at ``-v error``. Retry once at
            # ``-v warning`` to capture the real diagnostic without adding
            # overhead to healthy files or errors that already wrote stderr.
            remaining = self._deadline - monotonic()
            if (
                not self._stop.is_set()
                and remaining > 0
                and (
                    isinstance(error, _SilentProbeError)
                    or _SILENT_EXIT_RE.fullmatch(str(error)) is not None
                )
            ):
                try:
                    output = run(self._command("warning", path, options), remaining)
                except subprocess.TimeoutExpired:
                    raise error from None
                except ValueError as diagnostic:
                    raise _DiagnosticProbeError(str(diagnostic)) from None
            else:
                raise
        try:
            document = json.loads(output)
        except json.JSONDecodeError as error:
            raise ValueError(f"ffprobe answered no JSON: {error}") from None
        if not isinstance(document, dict):
            raise ValueError("ffprobe answered no JSON object")  # noqa: TRY004 -- a bad answer, not a bad argument
        return cast(Json, document)

    def read(self, path: Path, *, timeout: float | None = None) -> MediaFacts:
        """Raises ``ValueError`` (and ``OSError``, ``TimeoutExpired``) for a
        file ffprobe could not read: ``UnreadableVideo`` when it is no video.

        ``timeout`` is what a caller with a deadline has left for this file: it
        can only shorten the reader's own limit, and when none is left the read
        times out without running ffprobe.
        """

        limit = self._timeout if timeout is None else min(timeout, self._timeout)
        if limit <= 0:
            raise subprocess.TimeoutExpired(self._ffprobe, limit)
        self._deadline = monotonic() + limit
        streams = ("-show_format", "-show_streams", "-show_chapters")
        try:
            document = self._document(path, "-probesize", "50000000", *streams)
        except _DiagnosticProbeError as error:
            raise ValueError(str(error)) from None
        except ValueError as error:
            if str(error).endswith(_INVALID_DATA):
                _read_ends(path)
                raise UnreadableVideo(str(error)) from None
            raise
        if needs_deeper_probe(document):
            document = self._document(
                path, "-probesize", "150000000", "-analyzeduration", "150000000", *streams
            )
        position = needs_frame(document)
        frame = (
            None
            if position is None
            else self._document(
                path,
                "-read_intervals",
                "%+#1",
                "-select_streams",
                f"v:{position}",
                "-show_frames",
                "-show_entries",
                "frame=side_data_list",
            )
        )
        return read_probe(document, frame)


# -- upstream's MediaInfoFormatter: what a file's facts are called. Shared by
# the compat ``mediaInfo`` object and the ``{MediaInfo ...}`` naming tokens.

_POSITION_RE = re.compile(r"^\d\.\d")

_DTS_PROFILES = {
    "DTS:X": "DTS-X",
    "DTS-HD MA + DTS:X": "DTS-X",
    "DTS-HD MA + DTS:X IMAX": "DTS-X",
    "DTS-HD MA": "DTS-HD MA",
    "DTS-ES": "DTS-ES",
    "DTS-HD HRA": "DTS-HD HRA",
    "DTS Express": "DTS Express",
    "DTS 96/24": "DTS 96/24",
}
_SIMPLE_AUDIO = {
    "flac": "FLAC",
    "ac3": "AC3",
    "mp3": "MP3",
    "mp2": "MP2",
    "opus": "Opus",
    "vorbis": "Vorbis",
    "wmav1": "WMA",
    "wmav2": "WMA",
    "wmapro": "WMA",
}
_SIMPLE_VIDEO = {
    "mpeg2video": "MPEG2",
    "mpeg1video": "MPEG",
    "vc1": "VC1",
    "av1": "AV1",
    "vp7": "VP7",
    "vp8": "VP8",
    "vp9": "VP9",
    "wmv1": "WMV",
    "wmv2": "WMV",
    "wmv3": "WMV",
}
_UNNAMED_VIDEO = frozenset(
    {"qtrle", "rpza", "rv10", "rv20", "rv30", "rv40", "cinepak", "rawvideo", "msvideo1"}
)
_DYNAMIC_RANGE_TYPES = {
    "dolby-vision": "DV",
    "dolby-vision-hdr10": "DV HDR10",
    "dolby-vision-hdr10-plus": "DV HDR10Plus",
    "dolby-vision-hlg": "DV HLG",
    "dolby-vision-sdr": "DV SDR",
    "hdr10": "HDR10",
    "hdr10-plus": "HDR10Plus",
    "hlg10": "HLG",
    "pq10": "PQ",
}


def audio_channels(track: AudioTrack | None) -> float | int:
    """``FormatAudioChannels``: the layout's ``5.1``, else the channel count."""

    if track is None:
        return 0
    match = _POSITION_RE.match(track.channel_layout)
    if match is not None and float(match.group()) != 0:
        return float(match.group())
    return track.channels


def audio_codec(track: AudioTrack | None) -> str:
    """``FormatAudioCodec``."""

    if track is None or not track.codec.strip():
        return ""
    name, tag, profile = track.codec.strip(), track.codec_tag, track.profile
    if tag == "thd+":
        return "TrueHD Atmos"
    if name == "truehd":
        return "TrueHD Atmos" if profile == "Dolby TrueHD + Dolby Atmos" else "TrueHD"
    if name == "dts":
        return _DTS_PROFILES.get(profile, "DTS")
    if tag == "ec+3":
        return "EAC3 Atmos"
    if name == "eac3":
        return "EAC3 Atmos" if profile == "Dolby Digital Plus + Dolby Atmos" else "EAC3"
    if name == "aac":
        if tag == "A_AAC/MPEG4/LC/SBR":
            return "HE-AAC"
        return profile if profile in ("HE-AAC", "xHE-AAC") else "AAC"
    if name.startswith(("pcm_", "adpcm_")):
        return "PCM"
    return _SIMPLE_AUDIO.get(name, name)


def _scene_match(scene_name: str, *tokens: str) -> str:
    """``GetSceneNameMatch``: the first token the release name carries, else
    the last."""

    stem = scene_name.strip()
    if Path(stem).suffix.lower() in VIDEO_SUFFIXES:
        stem = stem[: -len(Path(stem).suffix)]
    folded = stem.casefold()
    return next((token for token in tokens if token.casefold() in folded), tokens[-1])


def video_codec(facts: MediaFacts, scene_name: str, *, names_vvc: bool) -> str:
    """``FormatVideoCodec``."""

    video = facts.video
    if video is None or not video.codec.strip():
        return ""
    name, tag = video.codec.strip(), video.codec_tag
    if tag == "x264":
        return "x264"
    if name == "h264":
        return _scene_match(scene_name, "AVC", "x264", "h264")
    if tag == "x265":
        return "x265"
    if name == "hevc":
        return _scene_match(scene_name, "HEVC", "x265", "h265")
    if names_vvc:
        if tag == "x266":
            return "x266"
        if name == "vvc":
            return _scene_match(scene_name, "VVC", "x266", "h266")
    if name == "mpeg4" or "msmpeg4" in name:
        if tag.upper() == "XVID":
            return "XviD"
        if tag in ("DIV3", "DX50") or tag.upper() == "DIVX":
            return "DivX"
        return ""
    if "vp6" in name:
        return "VP6"
    if name in _UNNAMED_VIDEO:
        return ""
    return _SIMPLE_VIDEO.get(name, name)


def dynamic_range(hdr: str) -> str:
    """``FormatVideoDynamicRange``."""

    return "HDR" if hdr != "none" else ""


def dynamic_range_type(hdr: str) -> str:
    """``FormatVideoDynamicRangeType``."""

    return _DYNAMIC_RANGE_TYPES.get(hdr, "")
