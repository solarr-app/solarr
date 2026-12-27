"""Opaque release-reading seam decoupling core from media-specific parsers."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Protocol, runtime_checkable

from solarr.quality import QualityRegistry
from solarr_parser import (
    Language,
    ParsedRelease,
    Revision,
    TitleContext,
    parse,
    parse_candidates,
    parse_path_candidates,
    parse_release_group,
    parse_season_title,
)

__all__ = [
    "DEFAULT_VIDEO_READER",
    "ReleaseReader",
    "ReleaseReading",
    "TitleInheritingReader",
    "VideoReleaseReader",
    "unmatched_quality_label",
]


@dataclass(frozen=True, slots=True)
class ReleaseReading:
    """Media-agnostic decision & naming facts extracted from one opaque reading."""

    release_title: str
    quality_definition_id: str | None
    revision: Revision
    languages: tuple[Language, ...]
    release_group: str | None
    edition: str | None
    #: Opaque module-private payload (e.g. ParsedRelease for video modules).
    detail: object


class ReleaseReader(Protocol):
    """Domain-specific parser that translates release titles/paths into ReleaseReadings."""

    @property
    def domain(self) -> str: ...

    def parse_title(self, title: str) -> ReleaseReading | None: ...

    def parse_candidates(self, release_value: str) -> tuple[ReleaseReading, ...]: ...

    def parse_path_candidates(self, path: str) -> tuple[ReleaseReading, ...]: ...

    def fallback_candidates(self, release_value: str) -> tuple[ReleaseReading, ...]: ...

    def parse_with_context(
        self, release_value: str, context: object
    ) -> tuple[ReleaseReading, ...]: ...

    def parse_path_with_context(self, path: str, context: object) -> tuple[ReleaseReading, ...]: ...

    def release_group(self, title: str) -> str | None: ...


@runtime_checkable
class TitleInheritingReader(Protocol):
    """Optional capability for readers that fill untitled path readings from a grabbed release."""

    def inherit_title(
        self, readings: tuple[ReleaseReading, ...], grabbed: ReleaseReading
    ) -> tuple[ReleaseReading, ...]: ...


class VideoReleaseReader:
    """Shared ReleaseReader for movie and tv, backed by solarr-parser."""

    def __init__(self, registry: QualityRegistry | None = None) -> None:
        self._registry = QualityRegistry() if registry is None else registry

    @property
    def domain(self) -> str:
        return "video"

    def wrap(self, parsed: ParsedRelease) -> ReleaseReading:
        matched = self._registry.match(parsed.quality)
        return ReleaseReading(
            release_title=parsed.release_title,
            quality_definition_id=None if matched is None else matched.id,
            revision=parsed.quality.revision,
            languages=parsed.languages,
            release_group=parsed.release_group,
            edition=parsed.edition,
            detail=parsed,
        )

    def parse_title(self, title: str) -> ReleaseReading | None:
        parsed = parse(title)
        return None if parsed is None else self.wrap(parsed)

    def parse_candidates(self, release_value: str) -> tuple[ReleaseReading, ...]:
        return tuple(self.wrap(item) for item in parse_candidates(release_value))

    def parse_path_candidates(self, path: str) -> tuple[ReleaseReading, ...]:
        return tuple(self.wrap(item) for item in parse_path_candidates(path))

    def fallback_candidates(self, release_value: str) -> tuple[ReleaseReading, ...]:
        release = parse_season_title(release_value)
        return () if release is None else (self.wrap(release),)

    def parse_with_context(self, release_value: str, context: object) -> tuple[ReleaseReading, ...]:
        if isinstance(context, TitleContext):
            return tuple(
                self.wrap(item) for item in parse_candidates(release_value, context=context)
            )
        return self.parse_candidates(release_value)

    def parse_path_with_context(self, path: str, context: object) -> tuple[ReleaseReading, ...]:
        if isinstance(context, TitleContext):
            return tuple(self.wrap(item) for item in parse_path_candidates(path, context=context))
        return self.parse_path_candidates(path)

    def release_group(self, title: str) -> str | None:
        return parse_release_group(title)

    def inherit_title(
        self, readings: tuple[ReleaseReading, ...], grabbed: ReleaseReading
    ) -> tuple[ReleaseReading, ...]:
        if not isinstance(grabbed.detail, ParsedRelease):
            return readings
        grabbed_parsed = grabbed.detail
        updated: list[ReleaseReading] = []
        for reading in readings:
            if not isinstance(reading.detail, ParsedRelease):
                updated.append(reading)
                continue
            parsed = reading.detail
            if parsed.title or parsed.all_titles:
                updated.append(reading)
            else:
                updated.append(
                    self.wrap(
                        replace(
                            parsed,
                            title=grabbed_parsed.title,
                            all_titles=grabbed_parsed.all_titles,
                        )
                    )
                )
        return tuple(updated)


#: Shared default video reader so MovieModule and TvModule reuse one domain pass.
DEFAULT_VIDEO_READER = VideoReleaseReader(QualityRegistry())


def unmatched_quality_label(reading: ReleaseReading) -> str:
    """Human-readable label for a reading whose quality matched no definition."""

    if isinstance(reading.detail, ParsedRelease):
        quality = reading.detail.quality
        return f"{quality.source.value}/{int(quality.resolution)}/{quality.modifier.value}"
    return reading.quality_definition_id or "unknown"
