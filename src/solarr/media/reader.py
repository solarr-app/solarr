"""Opaque release-reading seam decoupling core from media-specific parsers."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Protocol, runtime_checkable

from solarr.quality.definitions import VIDEO_DOMAIN, QualityRegistry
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
from solarr_plugin_api import Release

__all__ = [
    "DEFAULT_VIDEO_READER",
    "OfferReader",
    "ReleaseReader",
    "ReleaseReading",
    "TitleInheritingReader",
    "VideoReleaseReader",
    "require_video_detail",
    "unmatched_quality_label",
    "video_detail",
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


@runtime_checkable
class OfferReader(Protocol):
    """Optional capability for readers that use what an indexer states beside a release's name."""

    def with_offer(
        self, readings: tuple[ReleaseReading, ...], offered: Release
    ) -> tuple[ReleaseReading, ...]: ...


@runtime_checkable
class FolderReader(Protocol):
    """A reader that reads a folder's name otherwise than a release's."""

    def parse_folder_candidates(self, folder: str) -> tuple[ReleaseReading, ...]: ...


class VideoReleaseReader:
    """Shared ReleaseReader for movie and tv, backed by solarr-parser."""

    def __init__(self, registry: QualityRegistry | None = None) -> None:
        self._registry = QualityRegistry() if registry is None else registry

    @property
    def domain(self) -> str:
        return VIDEO_DOMAIN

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
        grabbed_parsed = video_detail(grabbed)
        if grabbed_parsed is None:
            return readings
        updated: list[ReleaseReading] = []
        for reading in readings:
            parsed = video_detail(reading)
            if parsed is None or parsed.title or parsed.all_titles:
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


def video_detail(reading: ReleaseReading) -> ParsedRelease | None:
    """Return the video ``ParsedRelease`` payload of ``reading``, or None if non-video."""

    return reading.detail if isinstance(reading.detail, ParsedRelease) else None


def require_video_detail(reading: ReleaseReading) -> ParsedRelease:
    """Return the video ``ParsedRelease`` payload of ``reading``, or raise ``TypeError``."""

    if not isinstance(reading.detail, ParsedRelease):
        raise TypeError(
            f"release reading detail is {type(reading.detail).__name__}, not ParsedRelease"
        )
    return reading.detail


def unmatched_quality_label(reading: ReleaseReading) -> str:
    """Human-readable label for a reading whose quality matched no definition."""

    parsed = video_detail(reading)
    if parsed is not None:
        quality = parsed.quality
        return f"{quality.source.value}/{int(quality.resolution)}/{quality.modifier.value}"
    return reading.quality_definition_id or "unknown"
