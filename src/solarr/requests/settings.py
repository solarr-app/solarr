"""The root folder and quality profile a requested title is added with.

One pair per media type, named by its ``MetadataKind`` value and saved for the
whole host. A requester never chooses or sees either; until both are set and
still exist, the media type cannot be requested.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from solarr.quality.definitions import QualityProfile
from solarr.storage.folders import RootFolder
from solarr.system.diagnostics import SettingValues

__all__ = ["RequestDefaultSettings", "RequestDefaults"]

logger = logging.getLogger(__name__)

_FOLDER_SETTING = "requests.root_folder."
_PROFILE_SETTING = "requests.profile."


class _RootFolders(Protocol):
    def get(self, key: str) -> RootFolder: ...


class _Profiles(Protocol):
    def get(self, key: str) -> QualityProfile: ...


@dataclass(frozen=True, slots=True)
class RequestDefaults:
    root_folder_key: str
    profile_key: str


class RequestDefaultSettings:
    """The saved defaults; an unknown media type raises ``LookupError``."""

    def __init__(
        self,
        settings: SettingValues,
        root_folders: _RootFolders,
        profiles: _Profiles,
        domains: Mapping[str, str],
    ) -> None:
        """``domains`` gives each media type's quality domain."""

        self._settings = settings
        self._root_folders = root_folders
        self._profiles = profiles
        self._domains = dict(domains)

    def get(self, kind: str) -> RequestDefaults | None:
        """The pair to add with; None when unset, or when either is gone."""

        domain = self._domain(kind)
        folder, profile = self._saved(kind)
        if folder is None or profile is None:
            return None
        try:
            self._root_folders.get(folder)
            if self._profiles.get(profile).domain != domain:
                return None
        except LookupError:
            return None
        return RequestDefaults(folder, profile)

    def stored(self) -> Mapping[str, tuple[str | None, str | None]]:
        """Each media type's saved folder and profile, whether or not they still exist."""

        return {kind: self._saved(kind) for kind in self._domains}

    def set(self, kind: str, *, root_folder_key: str | None, profile_key: str | None) -> None:
        """Save both choices of one media type; None clears the one it names."""

        domain = self._domain(kind)
        if root_folder_key is not None:
            root_folder_key = self._root_folders.get(root_folder_key).key
        if profile_key is not None:
            actual = self._profiles.get(profile_key).domain
            if actual != domain:
                raise ValueError(
                    f"quality profile {profile_key!r} belongs to domain {actual!r}, not {domain!r}"
                )
        # The store holds text only, so an empty value is a cleared choice.
        self._settings.set(_FOLDER_SETTING + kind, root_folder_key or "")
        self._settings.set(_PROFILE_SETTING + kind, profile_key or "")
        logger.info(
            "defaults for requested %s titles: root folder %s, quality profile %s",
            kind,
            root_folder_key or "unset",
            profile_key or "unset",
        )

    def _domain(self, kind: str) -> str:
        try:
            return self._domains[kind]
        except KeyError as error:
            raise LookupError(f"unknown media type: {kind!r}") from error

    def _saved(self, kind: str) -> tuple[str | None, str | None]:
        return (
            self._settings.get(_FOLDER_SETTING + kind) or None,
            self._settings.get(_PROFILE_SETTING + kind) or None,
        )
