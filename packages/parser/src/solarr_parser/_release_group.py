"""Release-group extraction, ported from Sonarr/Radarr.

Sources, pinned to the commits the corpus was extracted from:

* Sonarr ``fe09a68`` ``src/NzbDrone.Core/Parser/ReleaseGroupParser.cs``
* Radarr ``ca45160`` ``src/NzbDrone.Core/Parser/ReleaseGroupParser.cs``

The two implementations share one pipeline (strip extension, strip website
prefix and tracker suffix, take a leading bracket as a fansub group, strip
re-uploader junk, then exception lists before the positional dash rule) but
carry different hand-maintained exception lists. This port merges both lists,
since one parser serves both media types. Where they disagree on check order —
Sonarr tries the end-anchored list before the exact list, Radarr the reverse —
the exact list goes first: the corpus expects ``… Tigole) [QxR]`` to resolve
to ``QxR``, which only the exact-first order produces once the merged
end-anchored list contains Tigole.

.NET regexes allow variable-length lookbehind; Python's ``re`` does not, so
``ReleaseGroupRegex`` is emulated by an explicit scan in ``_scene_group``.
"""

from __future__ import annotations

import re

from ._tokens import CONTAINER_EXTENSIONS, DOWNLOAD_JOB_EXTENSIONS, extension_alternation

_EXTENSION_RE = re.compile(
    rf"\.(?:{extension_alternation(CONTAINER_EXTENSIONS | DOWNLOAD_JOB_EXTENSIONS | {'mpeg'})})$",
    re.IGNORECASE,
)

# ParserCommon.WebsitePrefixRegex
_WEBSITE_PREFIX_RE = re.compile(
    r"^(?:(?:\[|\()\s*)?(?:www\.)?[-a-z0-9-]{1,256}\.(?<!Naruto-Kun\.)"
    r"(?:[a-z]{2,6}\.[a-z]{2,6}|xn--[a-z0-9-]{4,}|[a-z]{2,})\b"
    r"(?:\s*(?:\]|\))|[ -]{2,})[ -]*",
    re.IGNORECASE,
)

# ParserCommon.CleanTorrentSuffixRegex
_TORRENT_SUFFIX_RE = re.compile(r"\[(?:ettv|rartv|rarbg|cttv|publichd)\]$", re.IGNORECASE)

# AnimeReleaseGroupRegex
_ANIME_SUBGROUP_RE = re.compile(
    r"^(?:\[(?P<subgroup>(?!\s).+?(?<!\s))\](?:_|-|\s|\.)?)", re.IGNORECASE
)

# CleanReleaseGroupRegex: Sonarr's episode-prefix strip plus the union of both
# junk-suffix lists (Radarr adds "Obfuscation", Sonarr adds "[N-Z-B]").
_CLEAN_RELEASE_GROUP_RE = re.compile(
    r"^(.*?[-._ ](S\d+E\d+)[-._ ])"
    r"|(-(RP|1|NZBGeek|\[N-Z-B\]|Obfuscated|Obfuscation|Scrambled|sample|Pre|postbot"
    r"|xpost|Rakuv[a-z0-9]*|WhiteRev|BUYMORE|AsRequested|AlternativeToRequested|GEROV"
    r"|Z0iDS3N|Chamele0n|4P|4Planet|AlteZachen|RePACKPOST))+$",
    re.IGNORECASE,
)

# ExceptionReleaseGroupRegexExact (union): signatures that don't follow -RlsGrp,
# recognised literally wherever they appear.
_EXCEPTION_EXACT_RE = re.compile(
    r"\b(?:KRaLiMaRKo|E\.N\.D|D-Z0N3|Koten_Gars|BluDragon|ZØNEHD|HQMUX|VARYG|YIFY"
    r"|YTS(?:.(?:MX|LT|AG))?|TMd|Eml HDTeam|LMain|DarQ|BEN[_. ]THE[_. ]MEN|TAoE|QxR"
    r"|126811|Fight-BB|KCRT|Vialle)\b",
    re.IGNORECASE,
)

# ExceptionReleaseGroupRegex (union): groups whose releases end with "RlsGrp)"
# or "RlsGrp]".
_EXCEPTION_SUFFIX_RE = re.compile(
    r"(?<=[._ \[])(?:Joy|ImE|UTR|t3nzin|Anime Time|Project Angel|Hakata Ramen|HONE"
    r"|GiLG|Vyndros|SEV|Garshasp|Kappa|Natty|RCVR|SAMPA|YOGI|r00t|EDGE2020|RZeroX"
    r"|Celdra|Silence|afm72|Panda|Ghost|MONOLITH|Tigole|FreetheFish|Anna|Bandi|Qman"
    r"|theincognito|HDO|DusIctv|DHD|CtrlHD|-ZR-|XZVN|ADC|RH|Kametsu)(?=\]|\))",
    re.IGNORECASE,
)

# InvalidReleaseGroupRegex
_INVALID_GROUP_RE = re.compile(r"^([se]\d+|[0-9a-f]{8})$", re.IGNORECASE)

# ReleaseGroupRegex, decomposed for the scan in _scene_group. The upstream
# pattern is
#
#   -(?<releasegroup>TOKEN(?<part2>-TOKEN)?
#       (?!.+?(?:HDTV|SDTV|480p|576p|720p|1080p|2160p)))
#   (?<!(?:BEHIND-ALTERNATIVES)(?:\k<part2>)?)
#   (?:\b|[-._ ]|$)
#   |[-._ ]\[(?<releasegroup>TOKEN)\]$
#
# with TOKEN = [A-Za-zÀ-ÖØ-öø-ÿ0-9]+ (Sonarr's class; Radarr's [a-z0-9] with
# IgnoreCase is a subset) and BEHIND-ALTERNATIVES the union of both token
# lists. The variable-length lookbehind is what re cannot express.
_RG_CHARS = "A-Za-zÀ-ÖØ-öø-ÿ0-9"
_RG_TOKEN_RE = re.compile(rf"[{_RG_CHARS}]+")
_RG_RUN_RE = re.compile(rf"[{_RG_CHARS}]+(?:-[{_RG_CHARS}]+)?")
_AFTER_KEYWORD_RE = re.compile(r"HDTV|SDTV|480p|576p|720p|1080p|2160p", re.IGNORECASE)
_BEHIND_BLOCKED_RE = re.compile(
    r"(?:HDTV|SDTV|WEB-DL|WEB-Rip|Blu-Ray|480p|576p|720p|1080p|2160p|DTS-HD|DTS-X"
    r"|DTS-MA|DTS-ES|-ES|-EN|-CAT|-ENG|-JAP|-GER|-FRA|-FRE|-ITA|-HDRip|\d{1,2}-bit"
    r"|[ ._]\d{4}-\d{2}|-\d{2}|tmdb(?:id)?-\d+|tt\d{7,8})$",
    re.IGNORECASE,
)
_TRAILING_BRACKET_GROUP_RE = re.compile(rf"[-._ ]\[([{_RG_CHARS}]+)\]$")


def _is_word_char(character: str) -> bool:
    return character.isalnum() or character == "_"


def _behind_blocked(prefix: str, part2: str | None) -> bool:
    """The emulated negative lookbehind at the end of a dash candidate."""
    if _BEHIND_BLOCKED_RE.search(prefix) is not None:
        return True
    if part2 is not None and prefix.casefold().endswith(part2.casefold()):
        return _BEHIND_BLOCKED_RE.search(prefix[: -len(part2)]) is not None
    return False


def _scene_group(text: str) -> str | None:
    """The dash-signed tail, mirroring upstream ``ReleaseGroupRegex``.

    Scans dashes left to right the way .NET's engine would, trying the
    double-barrelled reading (``Erai-raws``) before the single token, and
    keeps the last accepted match — upstream takes ``Matches(...).Last()``.
    """
    last: str | None = None
    position = 0
    while (dash := text.find("-", position)) != -1:
        run = _RG_RUN_RE.match(text, dash + 1)
        if run is None:
            position = dash + 1
            continue
        token = _RG_TOKEN_RE.match(text, dash + 1)
        assert token is not None
        candidates: list[tuple[int, str | None]] = []
        if run.end() != token.end():
            candidates.append((run.end(), text[token.end() : run.end()]))
        candidates.append((token.end(), None))
        for end, part2 in candidates:
            if end < len(text) and _is_word_char(text[end]) and text[end] not in "-._ ":
                continue
            if _AFTER_KEYWORD_RE.search(text, end + 1) is not None:
                continue
            if _behind_blocked(text[:end], part2):
                continue
            last = text[dash + 1 : end]
            position = end
            break
        else:
            position = dash + 1

    bracket = _TRAILING_BRACKET_GROUP_RE.search(text)
    if bracket is not None:
        return bracket.group(1)
    return last


def parse_release_group(title: str) -> str | None:
    """Extract the release group, or ``None`` when the name has none."""
    text = _EXTENSION_RE.sub("", title.strip())
    text = _WEBSITE_PREFIX_RE.sub("", text)
    text = _TORRENT_SUFFIX_RE.sub("", text)

    anime = _ANIME_SUBGROUP_RE.match(text)
    if anime is not None:
        return anime.group("subgroup")

    text = _CLEAN_RELEASE_GROUP_RE.sub("", text)

    exact_matches = list(_EXCEPTION_EXACT_RE.finditer(text))
    if exact_matches:
        return exact_matches[-1].group(0)

    suffix_matches = list(_EXCEPTION_SUFFIX_RE.finditer(text))
    if suffix_matches:
        return suffix_matches[-1].group(0)

    group = _scene_group(text)
    if group is None or group.isdigit() or _INVALID_GROUP_RE.match(group) is not None:
        return None
    return group
