"""Quality parsing: source x resolution x modifier x revision.

Corpus-driven (``packages/parser/tests/corpus/*/quality_parser_fixture.yaml``
in the Solarr repo). The corpus is the spec: where a rule below looks
arbitrary it is because both upstreams behave that way and a fixture pins it.

Shape of the algorithm, in order:

1. split a trailing file extension off the name — it is a *fallback* signal,
   never allowed to beat a token in the name itself;
2. find the source token (ordered rules, first rule wins);
3. find the resolution: explicit ``1080p``/``1920x1080`` tokens first, then
   marketing aliases (``4k``, ``FHD``, ``HR``), then the extension;
4. find the modifier (disc image / remux / raw HD);
5. infer what is still unknown (a bare resolution implies broadcast TV; a
   remux with no other source implies Bluray);
6. parse the revision (PROPER/REPACK/RERIP/REAL/vN).
"""

from __future__ import annotations

import re
from collections.abc import Callable

from ._tokens import (
    PLAYABLE_EXTENSIONS,
    TECHNICAL_WORD_RE,
)
from ._tokens import TOKEN_END as _E
from ._tokens import TOKEN_START as _B
from .types import Detection, Modifier, Quality, Resolution, Revision, Source

_SEP = r"[ ._\-]"


def _c(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


# --- resolution ---------------------------------------------------------------

_RES_BY_GROUP: dict[str, Resolution] = {
    "r2160": Resolution.R2160,
    "r1080": Resolution.R1080,
    "r720": Resolution.R720,
    "r576": Resolution.R576,
    "r480": Resolution.R480,
    "r360": Resolution.R360,
}

# Explicit height tokens. ``p``/``i`` suffix required: a bare "1080" is far
# more likely a year, a bitrate or part of a hash than a resolution. Letters
# may precede the digits — release names glue the two together
# (``Bluray1080p``, ``BD720p``, ``4Kto1080p``) — but digits may not, or
# ``1920x1080p`` would read as 1080 twice and hashes would match.
_D = r"(?<!\d)"
_RES_EXPLICIT_RE = _c(
    rf"(?P<r2160>{_D}(?:2160|4320)[pi]{_E})"
    rf"|(?P<r1080>{_D}(?:1080|1440)[pi]{_E})"
    rf"|(?P<r720>{_D}(?:720|960)[pi]{_E})"
    rf"|(?P<r576>{_D}576[pi]{_E})"
    rf"|(?P<r480>{_D}(?:480|540)[pi]{_E})"
    rf"|(?P<r360>{_D}360[pi]{_E})"
    rf"|(?P<wxh>{_B}\d{{3,4}}x(?P<height>\d{{3,4}}){_E})"
)

# Marketing names. Consulted only when no explicit token was found, because
# both appear together and the explicit one is authoritative
# (``...2003.4K.BluRay.Remux.1080p...`` is a 1080p release).
_RES_ALIAS_RE = _c(
    rf"(?P<r2160>{_B}(?:4k|uhd|ultra{_SEP}?hd){_E})"
    rf"|(?P<r1080>{_B}(?:fhd|full{_SEP}?hd){_E})"
    rf"|(?P<r720>{_B}hr{_E})"
)

# Sonarr's own file naming writes the resolution into the quality bracket, so
# a bare ``[HDTV]`` there means 720p — unlike a loose "HDTV" token elsewhere
# in the name, which is the SDTV catch-all.
_BRACKETED_HDTV_RE = _c(r"\[hdtv\]")

_HEIGHT_TIERS: tuple[tuple[int, Resolution], ...] = (
    (2160, Resolution.R2160),
    (1080, Resolution.R1080),
    (720, Resolution.R720),
    (576, Resolution.R576),
    (480, Resolution.R480),
    (360, Resolution.R360),
)


def _resolution_for_height(height: int) -> Resolution:
    for threshold, resolution in _HEIGHT_TIERS:
        if height >= threshold:
            return resolution
    return Resolution.UNKNOWN


def _resolution_from(pattern: re.Pattern[str], text: str) -> Resolution:
    """First (leftmost) resolution token in ``text``, or UNKNOWN."""
    for match in pattern.finditer(text):
        groups = match.groupdict()
        height = groups.get("height")
        if height is not None:
            return _resolution_for_height(int(height))
        for name, value in groups.items():
            if value is not None and name in _RES_BY_GROUP:
                return _RES_BY_GROUP[name]
    return Resolution.UNKNOWN


# --- source -------------------------------------------------------------------

_WEB_TOKEN_RE = _c(rf"{_B}web{_E}")
_WORD_BEFORE_RE = _c(r"([a-z0-9]+)[^a-z0-9]*$")
_WORD_AFTER_RE = _c(r"^[^a-z0-9]*([a-z0-9]+)")


def _has_bare_web(text: str) -> bool:
    """Whether a standalone ``WEB`` token in ``text`` is a source tag.

    "WEB" on its own is ambiguous — it is also an ordinary English word
    (``Series.Title.S01E01.The.Web.MT-dd`` is not a web release). It reads as
    a source only when its neighbourhood says so: a technical token on either
    side (``1080p.NF.WEB.DDP5.1``, ``2160p.Hybrid.WEB.DV``), a bracket of its
    own (``[Web][MKV]``, ``(WEB 1080p HEVC Opus)``), or the end of the name
    (``1080p Viva MKV WEB``).
    """
    for match in _WEB_TOKEN_RE.finditer(text):
        before, after = text[: match.start()], text[match.end() :]
        if before.endswith(("[", "(")) or after.startswith(("]", ")")):
            return True
        previous_word = _WORD_BEFORE_RE.search(before)
        next_word = _WORD_AFTER_RE.search(after)
        if previous_word is None or next_word is None:
            return True
        if TECHNICAL_WORD_RE.match(previous_word.group(1)) or TECHNICAL_WORD_RE.match(
            next_word.group(1)
        ):
            return True
    return False


def _re(pattern: str) -> Callable[[str], bool]:
    compiled = _c(pattern)
    return lambda text: compiled.search(text) is not None


# Ordered: the first rule that matches anywhere in the name wins. Order
# encodes precedence between overlapping vocabularies (``DVDRip.ts`` is a DVD
# rip, not a telesync; ``HD.DVD`` is a Bluray-family disc, not a DVD).
_SOURCE_RULES: tuple[tuple[Callable[[str], bool], Source], ...] = (
    (
        _re(
            rf"{_B}(?:bd{_SEP}?(?:25|50|66|100)|m?blu{_SEP}?ray|bd{_SEP}?rip|br{_SEP}?rip"
            rf"|bd{_SEP}?remux|bdmux|bdmv|bdiso|bdlight|hd{_SEP}?dvd(?:rip)?"
            # A bare "BD" must not be hyphen-attached: ``-BD`` is a release
            # group (``...720p.WEB-DL.DD5.1.H.264-BD``), not a disc.
            rf"|uhd{_SEP}?bd(?:rip)?|uhd2bd|bd{_SEP}?r{_E}|(?<!-)bd)"
            # Sources are often glued straight onto the resolution
            # (``Bluray1080p``, ``BD720p``); the resolution pass reads it too.
            rf"(?:\d{{3,4}}[pi])?{_E}"
        ),
        Source.BLURAY,
    ),
    (_re(rf"{_B}(?:web{_SEP}?rip|webmux){_E}"), Source.WEBRIP),
    (
        # Streaming-service tags name the service and its tier
        # (``AmazonHD``, ``NetflixUHD``, ``AmazonSD``): they identify a WEB-DL,
        # and the tier is *not* a resolution — upstream reads none from them.
        _re(
            rf"{_B}(?:web{_SEP}?dl(?:mux)?"
            rf"|(?:amazon|itunes|maxdome|netflix|disney|hbomax|hulu|web)(?:sd|u?hd)){_E}"
        ),
        Source.WEBDL,
    ),
    (_has_bare_web, Source.WEBDL),
    (
        _re(
            rf"{_B}(?:hdtv(?:rip)?|pdtv|sdtv|dsr|dtvrip|dvbrip|tvrip"
            rf"|hd{_SEP}tv|sd{_SEP}tv){_E}"
        ),
        Source.TV,
    ),
    # The bare ``ts``/``tc``/``cam``/``wp`` tokens are aggressive — each is a
    # plausible title word or group initial — but this is deliberate upstream
    # parity: both C# parsers claim them, and rule order protects the common
    # cases (a real release states a stronger source first).
    (_re(rf"{_B}(?:tsrip|telesynch?|hdts|pdvd|pre{_SEP}?dvd|ts){_E}"), Source.TELESYNC),
    (_re(rf"{_B}(?:telecine|tc){_E}"), Source.TELECINE),
    (
        _re(rf"{_B}(?:(?:hd|hq|new)?{_SEP}?cam(?:{_SEP}?rip)?){_E}"),
        Source.CAM,
    ),
    (_re(rf"{_B}(?:workprint|wp){_E}"), Source.WORKPRINT),
    (
        _re(
            rf"{_B}(?:\d+x?)?dvd(?:{_SEP}?rip|{_SEP}?r|5|9|scr|mux)?{_E}"
            rf"|{_B}(?:xvidvd|ntsc|pal|secam){_E}"
        ),
        Source.DVD,
    ),
)


def _source_from_name(text: str) -> Source:
    for rule, source in _SOURCE_RULES:
        if rule(text):
            return source
    return Source.UNKNOWN


# --- modifier -----------------------------------------------------------------

_BRDISK_RE = _c(
    rf"{_B}(?:bdiso|bdmv|bd{_SEP}?(?:25|50|66|100)|complete{_SEP}?blu{_SEP}?ray"
    rf"|blu{_SEP}?ray{_SEP}?iso|hd{_SEP}?dvd|untouched|bd{_SEP}?r){_E}"
)
_REMUX_RE = _c(rf"{_B}(?:bd|uhd)?remux{_E}")
# German scene shorthand: a "German ML" (mehrsprachig) Bluray is a full-disc
# remux, never an encode — the tag is the only remux marker those names carry
# (``This.Wonderful.Movie.1991.German.ML.1080p.BluRay.AVC-GeRMaNSCeNEGRoUP``).
_GERMAN_ML_RE = _c(rf"{_B}german{_E}(?:.*){_B}ml{_E}")
# Disc-level video codecs. A Bluray that names one of these and no rip or
# encode marker was not re-encoded: it is the disc itself
# (``Movie Title 2014 1080p Blu-ray AVC DTS-HD MA 5.1-PTP``).
_DISC_CODEC_RE = _c(rf"{_B}(?:avc|vc{_SEP}?1|hevc|mpeg{_SEP}?2){_E}")
# Anything that says the disc was re-encoded, which rules the above out.
_ENCODED_RE = _c(rf"{_B}(?:[a-z0-9]*rip|[xh]{_SEP}?26[456]|av1|xvid|divx|web){_E}")
# Rips off a disc sit at the bottom tier when the name states no resolution;
# so does a Bluray carrying an SD codec.
_BD_RIP_RE = _c(rf"{_B}(?:bd|br){_SEP}?rip{_E}")
_SD_CODEC_RE = _c(rf"{_B}(?:xvid|divx){_E}")
# Sonarr's RawHD: broadcast transport streams, tagged by their MPEG-2 video.
_RAWHD_RE = _c(rf"{_B}(?:raw{_SEP}?hd|trollhd|mpeg{_SEP}?2){_E}")

# ``-Remux`` glued to a scene group name (``[TMS-Remux]``, ``-DHD-Remux``) is
# part of the group, not a statement about the release. Only these words
# legitimately precede a hyphenated remux tag.
_REMUX_PREFIXES = frozenset({"bd", "uhd", "hybrid", "bluray", "ray"})
_TRAILING_WORD_RE = _c(r"([a-z0-9]+)-$")


def _has_remux(text: str) -> bool:
    for match in _REMUX_RE.finditer(text):
        prefix = _TRAILING_WORD_RE.search(text[: match.start()])
        word: str | None = prefix.group(1) if prefix is not None else None
        if word is not None and word.lower() not in _REMUX_PREFIXES:
            continue
        return True
    return False


# --- extension fallback -------------------------------------------------------

_EXTENSION_RE = _c(r"\.([a-z0-9]{2,4})$")

# A trailing ``.token`` is only an extension if it names a container. Release
# names end in all sorts of things that fit the shape (``...S02E15.720p``).
_KNOWN_EXTENSIONS = PLAYABLE_EXTENSIONS

# What a container implies when the name says nothing. Deliberately sparse:
# only extensions the corpus actually pins. ``.webm``, ``.mp4`` and ``.ts``
# carry no quality expectation upstream and must stay unknown.
_EXTENSION_QUALITY: dict[str, tuple[Source, Resolution]] = {
    # ``.m2ts`` is the Bluray stream container — a file named nothing but its
    # episode title is a disc rip at the base HD tier.
    "m2ts": (Source.BLURAY, Resolution.R720),
    "mkv": (Source.TV, Resolution.R720),
    "avi": (Source.TV, Resolution.R480),
    "divx": (Source.TV, Resolution.R480),
    "xvid": (Source.TV, Resolution.R480),
    "wmv": (Source.TV, Resolution.R480),
}

_DISC_EXTENSIONS = frozenset({"iso", "img"})

# Containers that pin a resolution-less web release to the 720p tier, and the
# same signal written as a name token (``[Web][MKV][h264]``).
_HD_WEB_EXTENSIONS = frozenset({"mkv", "ts"})
_MKV_TOKEN_RE = _c(rf"{_B}mkv{_E}")

# 540p never comes off a broadcast or a disc.
_R540_RE = _c(rf"{_D}540[pi]{_E}")


# --- revision -----------------------------------------------------------------

_PROPER_RE = _c(rf"{_B}proper{_E}")
_REPACK_RE = _c(rf"{_B}(?:repack|rerip)(?P<count>\d+)?{_E}")
# Upstream counts only an upper-case REAL: lower-case "real" is an ordinary
# word in titles.
_REAL_RE = re.compile(r"(?<![A-Za-z0-9])REAL(?![A-Za-z0-9])")
# Anime re-release version. It must be anchored to something numeric: glued to
# the episode number (``01v2``, ``S01E01v2``), bracketed, or separated by a
# space from a token that ends in a number — the episode/year itself
# (``01 v2``, ``S01E01 v2``, ``2018 v2``) or a resolution
# (``[WEBDL-1080p v2]``). A "v3" loose after a word is part of a title
# (``[coldhell] Series v3 [BD720p]`` is a first release).
_VERSION_RE = _c(rf"(?:(?<=\d)|(?<=\[)|(?<=\d )|(?<=\d[pi] ))v(?P<version>[2-9]){_E}")


def _parse_revision(title: str) -> Revision:
    real = len(_REAL_RE.findall(title))
    repack = _REPACK_RE.search(title)
    if repack is not None:
        count = repack.group("count")
        return Revision(version=1 + (int(count) if count else 1), real=real, is_repack=True)
    if _PROPER_RE.search(title):
        return Revision(version=2, real=real, is_repack=False)
    version = _VERSION_RE.search(title)
    if version is not None:
        return Revision(version=int(version.group("version")), real=real, is_repack=False)
    return Revision(version=1, real=real, is_repack=False)


# --- public entry point -------------------------------------------------------


def parse_quality(title: str) -> Quality:
    raw = title.strip()
    extension_match = _EXTENSION_RE.search(raw)
    named: str = extension_match.group(1).lower() if extension_match is not None else ""
    if extension_match is not None and named in _KNOWN_EXTENSIONS:
        extension = named
        body = raw[: extension_match.start()]
    else:
        extension, body = "", raw

    source = _source_from_name(body)
    source_detection = Detection.NAME if source is not Source.UNKNOWN else Detection.UNKNOWN

    resolution = _resolution_from(_RES_EXPLICIT_RE, body)
    if resolution is Resolution.UNKNOWN:
        resolution = _resolution_from(_RES_ALIAS_RE, body)
    if resolution is Resolution.UNKNOWN and _BRACKETED_HDTV_RE.search(body):
        resolution = Resolution.R720
    resolution_detection = (
        Detection.NAME if resolution is not Resolution.UNKNOWN else Detection.UNKNOWN
    )

    modifier = Modifier.NONE
    if _BRDISK_RE.search(body) or (source is Source.BLURAY and extension in _DISC_EXTENSIONS):
        modifier = Modifier.BRDISK
    elif _has_remux(body) or (source is Source.BLURAY and _GERMAN_ML_RE.search(body)):
        modifier = Modifier.REMUX
        if source is Source.UNKNOWN:
            source, source_detection = Source.BLURAY, Detection.NAME
    elif source is Source.BLURAY and _DISC_CODEC_RE.search(body) and not _ENCODED_RE.search(body):
        # Checked after remux: every remux also names a disc codec.
        modifier = Modifier.BRDISK
    elif _RAWHD_RE.search(body) and source in (Source.TV, Source.UNKNOWN):
        modifier = Modifier.RAWHD
        if source is Source.UNKNOWN:
            source, source_detection = Source.TV, Detection.NAME

    # 540p is a streaming-only height (fansub web rips); with nothing else in
    # the name upstream files it as a web release, not a broadcast capture —
    # so it also outranks the container fallback below.
    if source is Source.UNKNOWN and _R540_RE.search(body):
        source, source_detection = Source.WEBDL, Detection.NAME

    fallback = _EXTENSION_QUALITY.get(extension)
    if fallback is not None:
        extension_source, extension_resolution = fallback
        if source is Source.UNKNOWN:
            source, source_detection = extension_source, Detection.EXTENSION
        if resolution is Resolution.UNKNOWN and source in (Source.TV, extension_source):
            resolution, resolution_detection = extension_resolution, Detection.EXTENSION

    # Web releases carry a resolution far more often than not; when one is
    # missing upstream assumes the lowest web tier, except that an MKV (named
    # or as the container) means the 720p tier.
    if source in (Source.WEBDL, Source.WEBRIP) and resolution is Resolution.UNKNOWN:
        if extension in _HD_WEB_EXTENSIONS:
            resolution, resolution_detection = Resolution.R720, Detection.EXTENSION
        elif _MKV_TOKEN_RE.search(body):
            resolution, resolution_detection = Resolution.R720, Detection.NAME
        else:
            resolution, resolution_detection = Resolution.R480, Detection.NAME

    # Disc releases have their own default ladder when the name is silent: a
    # disc image or a remux is a 1080p-tier release, a rip off the disc (or a
    # Bluray carrying an SD codec) is the 480p tier, and a plain Bluray with
    # nothing else to go on is the 720p tier. Sub-480 heights fold up into the
    # bottom tier — there is no Bluray360p.
    if source is Source.BLURAY:
        if resolution is Resolution.UNKNOWN:
            if modifier in (Modifier.REMUX, Modifier.BRDISK):
                resolution = Resolution.R1080
            elif _BD_RIP_RE.search(body) or _SD_CODEC_RE.search(body):
                resolution = Resolution.R480
            else:
                resolution = Resolution.R720
            # A default off the disc-tier ladder, not a token read from the
            # name — resolution_detection stays Unknown (already is).
        elif resolution < Resolution.R480:
            resolution = Resolution.R480

    # A resolution with no source at all is a broadcast capture upstream: the
    # HDTV tier is the catch-all both parsers fall back to. This is a default,
    # not a name token, so source_detection stays Unknown (already is).
    if source is Source.UNKNOWN and resolution is not Resolution.UNKNOWN:
        source = Source.TV

    return Quality(
        source=source,
        resolution=resolution,
        modifier=modifier,
        revision=_parse_revision(raw),
        source_detection=source_detection,
        resolution_detection=resolution_detection,
    )
