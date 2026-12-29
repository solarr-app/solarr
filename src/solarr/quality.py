"""Host-owned quality definitions and unified profiles (ADR-0022 Decision 2).

Rank is data. A definition names one recognizable quality and the parsed
``(source, resolution, modifier)`` combinations that are that quality; a
profile is an ordered list of groups over those definitions. Nothing here reads
a media kind, and nothing here consults a revision: a re-release is the same
quality as what it re-releases, which is why :class:`Revision` only ever
tiebreaks inside one definition (:mod:`solarr.decision`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from solarr_parser import Language, Modifier, Quality, Resolution, Source

if TYPE_CHECKING:
    from pathlib import Path

    from solarr.media_info import MediaFacts

__all__ = [
    "AUDIOBOOK_DEFINITIONS",
    "AUDIOBOOK_DOMAIN",
    "DEFAULT_AUDIOBOOK_PROFILE",
    "DEFAULT_AUDIOBOOK_PROFILE_KEY",
    "DEFAULT_DEFINITIONS",
    "DEFAULT_PROFILE",
    "DEFAULT_PROFILE_KEY",
    "VIDEO_DOMAIN",
    "QualityCatalog",
    "QualityDefinition",
    "QualityGroup",
    "QualityProfile",
    "QualityProfileInUseError",
    "QualityRegistry",
    "grade_audio_bitrate",
    "grade_audio_facts",
    "usable_profiles",
]

#: Quality domain shared by the built-in video media types (movies and TV).
VIDEO_DOMAIN = "video"
#: Quality domain used by audiobooks.
AUDIOBOOK_DOMAIN = "audiobook"


def usable_profiles(domain: str, keys: Sequence[str]) -> str:
    """What a refused profile's message ends with: the profiles of ``domain`` instead."""

    if not keys:
        return f"there is no {domain} quality profile, so add one first"
    return f"{domain} quality profiles: {', '.join(map(repr, keys))}"


class QualityProfileInUseError(Exception):
    """A profile cannot be removed while a library target still names it.

    Distinct from a malformed request: the profile and the request are both
    valid, the current state is what refuses.
    """


# An unknown resolution is read as the lowest tier of its source rather than as
# its own quality: upstream does the same, and a profile that allows SD web
# releases would otherwise silently refuse the ones whose name omits a
# resolution entirely.
_SD = (
    Resolution.UNKNOWN,
    Resolution.R360,
    Resolution.R480,
    Resolution.R540,
    Resolution.R576,
)
# Bluray keeps 576p as its own definition, so its SD tier stops below it.
_BLURAY_SD = (Resolution.UNKNOWN, Resolution.R360, Resolution.R480, Resolution.R540)
# Theatrical-leak sources are named by their capture, not their resolution.
_LEAK = (*_SD, Resolution.R720, Resolution.R1080, Resolution.R2160)
# Raw and disc formats are recognized by the modifier at any HD resolution.
_HD = (Resolution.UNKNOWN, Resolution.R720, Resolution.R1080, Resolution.R2160)


@dataclass(frozen=True, slots=True)
class QualityDefinition:
    """One recognizable quality, scoped to a quality domain.

    Video definitions also state the parsed ``(source, resolution, modifier)``
    combinations that match them; non-video domains define pure
    ``(id, name, domain=...)`` entries without importing video parser enums.
    """

    id: str
    name: str
    source: Source | None = None
    resolutions: tuple[Resolution, ...] = ()
    modifier: Modifier = Modifier.NONE
    domain: str = VIDEO_DOMAIN

    def __post_init__(self) -> None:
        for value, label in (
            (self.id, "definition id"),
            (self.name, "definition name"),
            (self.domain, "definition domain"),
        ):
            if not value.strip():
                raise ValueError(f"quality {label} must be non-blank")
        if self.source is None:
            if self.resolutions:
                raise ValueError(
                    f"quality definition {self.id!r} names resolutions without a source"
                )
            return
        if not self.resolutions:
            raise ValueError(f"quality definition {self.id!r} covers no resolution")
        if len(set(self.resolutions)) != len(self.resolutions):
            raise ValueError(f"quality definition {self.id!r} repeats a resolution")

    @property
    def combinations(self) -> tuple[tuple[Source, Resolution, Modifier], ...]:
        if self.source is None:
            return ()
        return tuple((self.source, resolution, self.modifier) for resolution in self.resolutions)


DEFAULT_DEFINITIONS: tuple[QualityDefinition, ...] = (
    QualityDefinition("unknown", "Unknown", Source.UNKNOWN, _LEAK),
    QualityDefinition("workprint", "WORKPRINT", Source.WORKPRINT, _LEAK),
    QualityDefinition("cam", "CAM", Source.CAM, _LEAK),
    QualityDefinition("telesync", "TELESYNC", Source.TELESYNC, _LEAK),
    QualityDefinition("telecine", "TELECINE", Source.TELECINE, _LEAK),
    QualityDefinition("dvd-screener", "DVDSCR", Source.DVD, _SD, Modifier.SCREENER),
    QualityDefinition("regional", "REGIONAL", Source.DVD, _SD, Modifier.REGIONAL),
    QualityDefinition("sdtv", "SDTV", Source.TV, _SD),
    QualityDefinition("dvd", "DVD", Source.DVD, _SD),
    QualityDefinition("webdl-480p", "WEBDL-480p", Source.WEBDL, _SD),
    QualityDefinition("webrip-480p", "WEBRip-480p", Source.WEBRIP, _SD),
    QualityDefinition("bluray-480p", "Bluray-480p", Source.BLURAY, _BLURAY_SD),
    QualityDefinition("bluray-576p", "Bluray-576p", Source.BLURAY, (Resolution.R576,)),
    QualityDefinition("hdtv-720p", "HDTV-720p", Source.TV, (Resolution.R720,)),
    QualityDefinition("webdl-720p", "WEBDL-720p", Source.WEBDL, (Resolution.R720,)),
    QualityDefinition("webrip-720p", "WEBRip-720p", Source.WEBRIP, (Resolution.R720,)),
    QualityDefinition("bluray-720p", "Bluray-720p", Source.BLURAY, (Resolution.R720,)),
    QualityDefinition("hdtv-1080p", "HDTV-1080p", Source.TV, (Resolution.R1080,)),
    QualityDefinition("webdl-1080p", "WEBDL-1080p", Source.WEBDL, (Resolution.R1080,)),
    QualityDefinition("webrip-1080p", "WEBRip-1080p", Source.WEBRIP, (Resolution.R1080,)),
    QualityDefinition("bluray-1080p", "Bluray-1080p", Source.BLURAY, (Resolution.R1080,)),
    QualityDefinition(
        "bluray-1080p-remux",
        "Bluray-1080p Remux",
        Source.BLURAY,
        (Resolution.R1080,),
        Modifier.REMUX,
    ),
    QualityDefinition("hdtv-2160p", "HDTV-2160p", Source.TV, (Resolution.R2160,)),
    QualityDefinition("webdl-2160p", "WEBDL-2160p", Source.WEBDL, (Resolution.R2160,)),
    QualityDefinition("webrip-2160p", "WEBRip-2160p", Source.WEBRIP, (Resolution.R2160,)),
    QualityDefinition("bluray-2160p", "Bluray-2160p", Source.BLURAY, (Resolution.R2160,)),
    QualityDefinition(
        "bluray-2160p-remux",
        "Bluray-2160p Remux",
        Source.BLURAY,
        (Resolution.R2160,),
        Modifier.REMUX,
    ),
    QualityDefinition("raw-hd", "Raw-HD", Source.TV, _HD, Modifier.RAWHD),
    QualityDefinition("br-disk", "BR-DISK", Source.BLURAY, _HD, Modifier.BRDISK),
)

AUDIOBOOK_DEFINITIONS: tuple[QualityDefinition, ...] = (
    QualityDefinition("unknown", "Unknown", domain=AUDIOBOOK_DOMAIN),
    QualityDefinition("mp3-low", "MP3 Low (<96 kbps)", domain=AUDIOBOOK_DOMAIN),
    QualityDefinition("mp3-standard", "MP3 Standard (96-191 kbps)", domain=AUDIOBOOK_DOMAIN),
    QualityDefinition("mp3-high", "MP3 High (192+ kbps)", domain=AUDIOBOOK_DOMAIN),
    QualityDefinition("aac-standard", "AAC/M4A Standard", domain=AUDIOBOOK_DOMAIN),
    QualityDefinition("m4b-standard", "M4B Standard (<128 kbps)", domain=AUDIOBOOK_DOMAIN),
    QualityDefinition("m4b-high", "M4B High (128+ kbps)", domain=AUDIOBOOK_DOMAIN),
    QualityDefinition("flac", "FLAC Lossless", domain=AUDIOBOOK_DOMAIN),
)


@dataclass(frozen=True, slots=True)
class QualityGroup:
    """Quality definitions a profile treats as equal in rank."""

    definition_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.definition_ids:
            raise ValueError("a quality group must name at least one definition")
        if len(set(self.definition_ids)) != len(self.definition_ids):
            raise ValueError("a quality group repeats a definition")


@dataclass(frozen=True, slots=True)
class QualityProfile:
    """One media-kind-blind selection policy over quality definitions.

    ``groups`` is ordered worst to best. A definition no group names is not
    ranked last, it is disallowed: the difference between grabbing a CAM as a
    last resort and never grabbing one.
    """

    id: int | None
    key: str
    name: str
    groups: tuple[QualityGroup, ...]
    language: Language | None = None
    # Custom-format key to score. A format absent here scores nothing; that is
    # not the same as a format the profile forbids, which is what
    # ``min_format_score`` expresses.
    format_scores: Mapping[str, int] = field(default_factory=dict[str, int])
    min_format_score: int = 0
    # The quality at which a present file is good enough to stop searching. No
    # cutoff means the best ranked quality: a profile that names nothing is
    # never satisfied until it has the best it allows.
    cutoff: str | None = None
    cutoff_format_score: int = 0
    upgrade_allowed: bool = True
    # The smallest custom-format score increase an upgrade must show when it
    # does not improve the quality rank (ADR-0028 Decision 7). One is upstream's
    # default and says "any real improvement"; a larger value is how a user
    # stops the loop churning through releases that are barely better.
    min_upgrade_format_score: int = 1
    domain: str = VIDEO_DOMAIN

    def __post_init__(self) -> None:
        if self.min_upgrade_format_score < 1:
            raise ValueError(
                f"quality profile {self.key!r} requires a minimum upgrade score increase "
                f"of at least 1; {self.min_upgrade_format_score} would accept a tie as better"
            )
        for value, label in (
            (self.key, "profile key"),
            (self.name, "profile name"),
            (self.domain, "profile domain"),
        ):
            if not value.strip():
                raise ValueError(f"quality {label} must be non-blank")
        if not self.groups:
            raise ValueError(f"quality profile {self.key!r} allows no quality")
        seen: set[str] = set()
        for group in self.groups:
            for definition_id in group.definition_ids:
                if definition_id in seen:
                    raise ValueError(
                        f"quality profile {self.key!r} ranks {definition_id!r} more than once"
                    )
                seen.add(definition_id)

        if self.cutoff is not None and self.cutoff not in seen:
            raise ValueError(
                f"quality profile {self.key!r} cuts off at {self.cutoff!r}, which it does not rank"
            )

    @property
    def cutoff_rank(self) -> int:
        """The rank a present file must reach; the best allowed when unset."""

        if self.cutoff is None:
            return len(self.groups) - 1
        rank = self.rank(self.cutoff)
        # ``__post_init__`` refuses an unranked cutoff, so this cannot be None.
        assert rank is not None
        return rank

    @property
    def definition_ids(self) -> frozenset[str]:
        return frozenset(
            definition_id for group in self.groups for definition_id in group.definition_ids
        )

    def rank(self, definition_id: str) -> int | None:
        """The group index of ``definition_id``, or ``None`` when disallowed."""

        for rank, group in enumerate(self.groups):
            if definition_id in group.definition_ids:
                return rank
        return None


DEFAULT_PROFILE_KEY = "default"

# The tiers a library is expected to want without being configured: every
# ordinary broadcast, web, and disc quality, and none of the theatrical leaks,
# raw captures, or untouched discs a user has to ask for by name.
_DEFAULT_PROFILE_DEFINITIONS = tuple(
    definition.id
    for definition in DEFAULT_DEFINITIONS
    if definition.id
    not in {
        "unknown",
        "workprint",
        "cam",
        "telesync",
        "telecine",
        "dvd-screener",
        "regional",
        "raw-hd",
        "br-disk",
    }
)

DEFAULT_PROFILE = QualityProfile(
    None,
    DEFAULT_PROFILE_KEY,
    "Any",
    tuple(QualityGroup((definition_id,)) for definition_id in _DEFAULT_PROFILE_DEFINITIONS),
)

DEFAULT_AUDIOBOOK_PROFILE_KEY = "default-audiobook"

# ``unknown`` is ranked, and ranked lowest: many audiobook releases state no format.
DEFAULT_AUDIOBOOK_PROFILE = QualityProfile(
    None,
    DEFAULT_AUDIOBOOK_PROFILE_KEY,
    "Any Audiobook",
    tuple(QualityGroup((definition.id,)) for definition in AUDIOBOOK_DEFINITIONS),
    domain=AUDIOBOOK_DOMAIN,
)


def grade_audio_bitrate(container: str, bitrate: int) -> str:
    """The definition of an ``m4b`` or ``mp3`` at ``bitrate`` bits a second; 0 is unstated."""

    if container == "m4b":
        return "m4b-high" if bitrate >= 128_000 else "m4b-standard"
    if bitrate >= 192_000:
        return "mp3-high"
    if bitrate == 0 or bitrate >= 96_000:
        return "mp3-standard"
    return "mp3-low"


def grade_audio_facts(facts: MediaFacts | None, path: Path) -> str:
    """Map probed audio facts (or container suffix) to an audiobook definition id."""

    suffix = path.suffix.lower()
    if facts is not None and facts.audio:
        track = facts.audio[0]
        codec = track.codec.casefold()
        bitrate = track.bitrate
        # The codec decides, so a renamed file is what it holds; ``.m4b``
        # still tells an AAC book file from ``.m4a``.
        if codec in {"flac", "alac"}:
            return "flac"
        if codec == "mp3":
            return grade_audio_bitrate("mp3", bitrate)
        if suffix == ".m4b":
            return grade_audio_bitrate("m4b", bitrate)
        if codec in {"aac", "opus", "vorbis"}:
            return "aac-standard"
        if suffix == ".flac":
            return "flac"
        if suffix == ".mp3":
            return grade_audio_bitrate("mp3", bitrate)
        if suffix in {".m4a", ".aac", ".opus", ".ogg"}:
            return "aac-standard"
        return "unknown"
    return {
        ".flac": "flac",
        ".m4b": "m4b-standard",
        ".m4a": "aac-standard",
        ".aac": "aac-standard",
        ".opus": "aac-standard",
        ".ogg": "aac-standard",
        ".mp3": "mp3-standard",
    }.get(suffix, "unknown")


class QualityRegistry:
    """The ordered quality definitions one domain recognizes."""

    def __init__(
        self,
        definitions: Sequence[QualityDefinition] = DEFAULT_DEFINITIONS,
        *,
        domain: str | None = None,
    ) -> None:
        if not definitions:
            raise ValueError("a quality registry needs at least one definition")
        self._definitions = tuple(definitions)
        resolved_domain = self._definitions[0].domain if domain is None else domain
        if not resolved_domain.strip():
            raise ValueError("quality domain must be non-blank")
        self._domain = resolved_domain
        self._ranks: dict[str, int] = {}
        self._by_combination: dict[tuple[Source, Resolution, Modifier], QualityDefinition] = {}
        for rank, definition in enumerate(self._definitions):
            if definition.domain != self._domain:
                raise ValueError(
                    f"quality definition {definition.id!r} belongs to domain "
                    f"{definition.domain!r}, not {self._domain!r}"
                )
            if definition.id in self._ranks:
                raise ValueError(f"duplicate quality definition id: {definition.id!r}")
            self._ranks[definition.id] = rank
            for combination in definition.combinations:
                claimed = self._by_combination.get(combination)
                if claimed is not None:
                    raise ValueError(
                        f"quality definitions {claimed.id!r} and {definition.id!r} "
                        f"both claim {combination}"
                    )
                self._by_combination[combination] = definition

    @property
    def domain(self) -> str:
        return self._domain

    @property
    def definitions(self) -> tuple[QualityDefinition, ...]:
        return self._definitions

    def get(self, definition_id: str) -> QualityDefinition:
        rank = self._ranks.get(definition_id)
        if rank is None:
            raise LookupError(f"unknown quality definition: {definition_id!r}")
        return self._definitions[rank]

    def rank(self, definition_id: str) -> int:
        """Position in the registry, which is the definition's intrinsic order."""

        rank = self._ranks.get(definition_id)
        if rank is None:
            raise LookupError(f"unknown quality definition: {definition_id!r}")
        return rank

    def match(self, quality: Quality) -> QualityDefinition | None:
        """The definition a parsed quality is, or ``None`` when nothing is."""

        return self._by_combination.get((quality.source, quality.resolution, quality.modifier))

    def validate(self, definition_ids: Iterable[str]) -> None:
        unknown = sorted(
            definition_id for definition_id in definition_ids if definition_id not in self._ranks
        )
        if unknown:
            raise LookupError(f"unknown quality definitions: {', '.join(unknown)}")


class QualityCatalog:
    """Per-domain quality registries and built-in default profiles.

    Each domain owns its own :class:`QualityRegistry` and default
    :class:`QualityProfile`, so definition ids (including ``"unknown"``) and
    intrinsic rank order are scoped per domain rather than global.
    """

    def __init__(
        self,
        domains: Mapping[str, tuple[QualityRegistry, QualityProfile]] | None = None,
    ) -> None:
        entries = (
            {
                VIDEO_DOMAIN: (QualityRegistry(), DEFAULT_PROFILE),
                AUDIOBOOK_DOMAIN: (
                    QualityRegistry(AUDIOBOOK_DEFINITIONS, domain=AUDIOBOOK_DOMAIN),
                    DEFAULT_AUDIOBOOK_PROFILE,
                ),
            }
            if domains is None
            else dict(domains)
        )
        if not entries:
            raise ValueError("a quality catalog needs at least one domain")
        self._registries: dict[str, QualityRegistry] = {}
        self._defaults: dict[str, QualityProfile] = {}
        for domain, (registry, default_profile) in entries.items():
            if not domain.strip():
                raise ValueError("quality domain must be non-blank")
            if registry.domain != domain:
                raise ValueError(
                    f"quality registry domain {registry.domain!r} does not match {domain!r}"
                )
            if default_profile.domain != domain:
                raise ValueError(
                    f"default profile {default_profile.key!r} belongs to domain "
                    f"{default_profile.domain!r}, not {domain!r}"
                )
            registry.validate(default_profile.definition_ids)
            self._registries[domain] = registry
            self._defaults[domain] = default_profile

    @classmethod
    def default(cls, registry: QualityRegistry | None = None) -> QualityCatalog:
        """Catalog containing the default built-in quality domains."""

        video_registry = QualityRegistry() if registry is None else registry
        audiobook_registry = QualityRegistry(AUDIOBOOK_DEFINITIONS, domain=AUDIOBOOK_DOMAIN)
        return cls(
            {
                VIDEO_DOMAIN: (video_registry, DEFAULT_PROFILE),
                AUDIOBOOK_DOMAIN: (audiobook_registry, DEFAULT_AUDIOBOOK_PROFILE),
            }
        )

    @property
    def domains(self) -> tuple[str, ...]:
        return tuple(self._registries)

    def registry(self, domain: str) -> QualityRegistry:
        try:
            return self._registries[domain]
        except KeyError as exc:
            raise LookupError(f"unknown quality domain: {domain!r}") from exc

    def default_profile(self, domain: str) -> QualityProfile:
        try:
            return self._defaults[domain]
        except KeyError as exc:
            raise LookupError(f"unknown quality domain: {domain!r}") from exc
