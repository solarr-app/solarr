"""Subtitle files that follow their video (ADR-0069).

Which files of a release are a placed video's subtitles, what they are named
beside it, and which files in a library folder belong to a managed video. The
last is derived from the folder rather than stored: a subtitle belongs to the
video whose name it extends, so files Bazarr or a person placed follow a
rename or deletion as the ones an import placed do.
"""

from __future__ import annotations

import logging
import os
import stat
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from solarr.files.records import VIDEO_SUFFIXES
from solarr_parser import parse_basic_subtitle

__all__ = [
    "SUBTITLE_SUFFIXES",
    "ExtraFileConfiguration",
    "ExtraFileSettings",
    "is_regular_file",
    "matching_subtitles",
    "place_subtitles",
    "renamed_subtitle",
    "subtitles_of",
]

logger = logging.getLogger(__name__)

IMPORT_SETTING = "extra_files.import"
EXTENSIONS_SETTING = "extra_files.extensions"
DEFAULT_EXTENSIONS = "srt"

#: Upstream's ``SubtitleFileExtensions`` (develop, Extras/Subtitles).
SUBTITLE_SUFFIXES = frozenset(
    {
        ".aqt", ".ass", ".idx", ".jss", ".psb", ".rt", ".smi", ".srt", ".ssa",
        ".sub", ".txt", ".utf", ".utf8", ".utf-8", ".vtt",
    }
)  # fmt: skip


class SettingValues(Protocol):
    def get(self, key: str) -> str | None: ...

    def set(self, key: str, value: str) -> None: ...


@dataclass(frozen=True, slots=True)
class ExtraFileConfiguration:
    """Whether an import brings subtitle files along, and which extensions."""

    import_files: bool
    #: As saved: comma separated, the form upstream's setting takes.
    extensions: str

    @property
    def suffixes(self) -> frozenset[str]:
        """The saved extensions as file suffixes, the ones Solarr imports.

        Normalized as upstream's ``ExtraService`` does (spaces and dots
        trimmed, one dot added) and compared without case. Only subtitle
        extensions count: subtitles are the one extra kind Solarr manages.
        """

        wanted = {f".{part.strip(' .').lower()}" for part in self.extensions.split(",")}
        return frozenset(wanted & SUBTITLE_SUFFIXES)


class ExtraFileSettings:
    """Saved extra-file settings; an unsaved value is upstream's default."""

    def __init__(self, settings: SettingValues) -> None:
        self._settings = settings

    def current(self) -> ExtraFileConfiguration:
        extensions = self._settings.get(EXTENSIONS_SETTING)
        return ExtraFileConfiguration(
            self._settings.get(IMPORT_SETTING) == "true",
            DEFAULT_EXTENSIONS if extensions is None else extensions,
        )

    def update(self, configuration: ExtraFileConfiguration) -> ExtraFileConfiguration:
        extensions = ", ".join(
            dict.fromkeys(
                part.strip(" .").lower()
                for part in configuration.extensions.split(",")
                if part.strip(" .")
            )
        )
        unknown = sorted(
            part for part in extensions.split(", ") if part and f".{part}" not in SUBTITLE_SUFFIXES
        )
        if unknown:
            raise ValueError(
                "only subtitle extensions can be imported; not one: " + ", ".join(unknown)
            )
        saved = ExtraFileConfiguration(configuration.import_files, extensions)
        self._settings.set(IMPORT_SETTING, "true" if saved.import_files else "false")
        self._settings.set(EXTENSIONS_SETTING, saved.extensions)
        logger.info(
            "extra file import %s: %s",
            "on" if saved.import_files else "off",
            saved.extensions or "no extensions",
        )
        return saved


def matching_subtitles(
    video: Path,
    candidates: Sequence[Path],
    *,
    names_same_items: Callable[[Path], bool],
    only_video: bool,
) -> list[Path]:
    """The candidates that are ``video``'s subtitles, by upstream's rules.

    ``SubtitleService.ImportFiles``: a name starting with the video's name, or
    one naming the same items (upstream compares episodes or title and year;
    ``names_same_items`` asks the owning module). With no match, every
    candidate when the video is the only one in its folder.
    """

    stem = video.stem.casefold()
    matched: list[Path] = []
    for candidate in candidates:
        try:
            if candidate.stem.casefold().startswith(stem) or names_same_items(candidate):
                matched.append(candidate)
        except (LookupError, ValueError) as error:
            logger.warning("subtitle file %s was not matched: %s", candidate, error)
    if not matched and only_video:
        return list(candidates)
    return matched


def place_subtitles(
    video: Path,
    matched: Sequence[Path],
    place: Callable[[Path, Path], None],
) -> tuple[list[Path], list[str]]:
    """Place each matched subtitle beside ``video``; return what was placed
    and a note for each that was not.

    Named ``<video name>[.copy][.iso639-1][.tags]<ext>`` as upstream: files
    sharing language, tags and extension are numbered from 1, and a number is
    used up only by a placement that succeeded. ``place`` raises ``OSError``
    or ``ValueError`` for one it could not place.
    """

    groups: dict[tuple[str, tuple[str, ...], str], list[Path]] = {}
    for source in matched:
        info = parse_basic_subtitle(source.name)
        # Upstream unions the tags it captures, so a repeated one counts once.
        key = (info.language.iso639_1 or "", tuple(dict.fromkeys(info.tags)), source.suffix.lower())
        groups.setdefault(key, []).append(source)
    placed: list[Path] = []
    problems: list[str] = []
    for (code, tags, suffix), sources in groups.items():
        copy = 1
        for source in sources:
            parts = [str(copy)] if len(sources) > 1 else []
            parts.extend(part for part in (code, *tags) if part)
            name = "".join(f".{part}" for part in parts)
            destination = video.with_name(f"{video.stem}{name}{suffix}")
            try:
                place(source, destination)
            except (OSError, ValueError) as error:
                logger.warning("subtitle file %s was not imported: %s", source, error)
                problems.append(f"subtitle {source.name} was not imported: {error}")
                continue
            placed.append(destination)
            copy += 1
    return placed, problems


def subtitles_of(video: Path) -> list[Path]:
    """The subtitle files beside ``video`` that belong to it.

    A regular file (links are never followed) in the video's folder with a
    subtitle extension, named ``<video name>.<anything>``, unless another video
    in that folder has a longer name that it also extends: that subtitle is the
    other video's (``Movie.en.srt`` beside ``Movie.mkv``, but
    ``Movie.Extended.en.srt`` beside ``Movie.Extended.mkv`` too).
    """

    prefix = f"{video.stem}."
    try:
        with os.scandir(video.parent) as listed:
            entries = list(listed)
    except OSError as error:
        # Never raised: a folder that cannot be listed has no subtitles this
        # host can act on, and the caller's own work already happened.
        if not isinstance(error, FileNotFoundError):
            logger.warning("subtitle files beside %s were not listed: %s", video, error)
        return []
    others: list[str] = []
    subtitles: list[Path] = []
    for entry in entries:
        name = entry.name
        suffix = Path(name).suffix.lower()
        if suffix in VIDEO_SUFFIXES and name != video.name:
            stem = Path(name).stem
            if stem == video.stem:
                # ``Movie.avi`` beside ``Movie.mkv``: which one a subtitle
                # belongs to cannot be told, so neither takes them.
                return []
            if len(stem) > len(video.stem) and stem.startswith(prefix):
                others.append(f"{stem}.")
            continue
        if suffix not in SUBTITLE_SUFFIXES or not name.startswith(prefix):
            continue
        try:
            mode = entry.stat(follow_symlinks=False).st_mode
        except OSError:
            continue
        if stat.S_ISREG(mode):
            subtitles.append(Path(entry.path))
    return sorted(
        subtitle
        for subtitle in subtitles
        if not any(subtitle.name.startswith(other) for other in others)
    )


def is_regular_file(path: Path) -> bool:
    """Whether ``path`` is a regular file itself, not a link to one."""

    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


def renamed_subtitle(old_video: Path, new_video: Path, subtitle: Path) -> Path:
    """Where ``subtitle`` of ``old_video`` belongs once the video is ``new_video``."""

    return new_video.with_name(new_video.stem + subtitle.name[len(old_video.stem) :])
