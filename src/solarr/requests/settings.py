"""The root folder and quality profile a requested title is added with.

One pair per media type, named by its ``MetadataKind`` value and saved for the
whole host. A requester never chooses or sees either; until both are set and
still exist, the media type cannot be requested. A variant of a media type may
have a pair of its own, each choice of which stands in for the type's when it
can be used; it never decides whether the type can be requested.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from threading import Lock
from typing import Protocol

from solarr.host import WriteCoordinator
from solarr.quality.definitions import QualityProfile
from solarr.storage.folders import RootFolder
from solarr.system.diagnostics import SettingValues
from solarr.transaction import after_commit

__all__ = [
    "REQUESTS_ENABLED_SETTING",
    "RequestDefaultSettings",
    "RequestDefaults",
    "RequestSwitch",
    "requests_saved_on",
]

logger = logging.getLogger(__name__)

REQUESTS_ENABLED_SETTING = "requests.enabled"
_FOLDER_SETTING = "requests.root_folder."
_PROFILE_SETTING = "requests.profile."


def requests_saved_on(settings: SettingValues) -> bool:
    """Whether requests are saved as on; unsaved is off."""

    return settings.get(REQUESTS_ENABLED_SETTING) == "true"


class RequestSwitch:
    """Whether requests are switched on for this host (``requests.enabled``).

    Off unless saved as on, so a new and an upgraded host both start off.
    Held in memory once read and updated on commit inside the write lock,
    so checks never hit SQLite and a concurrent switch off is visible to
    every write that runs after it.
    """

    def __init__(
        self,
        settings: SettingValues,
        writes: WriteCoordinator,
        switched: Callable[[], None] = lambda: None,
    ) -> None:
        self._settings = settings
        self._writes = writes
        self._switched = switched
        self._lock = Lock()
        self._enabled = requests_saved_on(settings)

    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        def save() -> None:
            self._settings.set(REQUESTS_ENABLED_SETTING, "true" if enabled else "false")
            if not after_commit(lambda: self._apply(enabled)):
                self._apply(enabled)

        with self._lock:
            self._writes.run(save)
            logger.info("requests turned %s", "on" if enabled else "off")
        # Outside the lock, and last: whoever reads again reads all of the switch.
        self._switched()

    def _apply(self, enabled: bool) -> None:
        self._enabled = enabled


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
        variants: Mapping[str, tuple[str, ...]],
    ) -> None:
        """``domains`` gives each media type's quality domain, ``variants`` the
        variants of those that have any."""

        self._settings = settings
        self._root_folders = root_folders
        self._profiles = profiles
        self._domains = dict(domains)
        self._variants = dict(variants)

    def get(self, kind: str, variant: str | None = None) -> RequestDefaults | None:
        """The pair to add with; None when the type's own is unset or gone."""

        domain = self._domain(kind, variant)
        folder, profile = self._saved(kind)
        folder = self._usable_folder(folder)
        profile = self._usable_profile(profile, domain)
        if folder is None or profile is None:
            return None
        if variant is not None:
            own_folder, own_profile = self._saved(kind, variant)
            folder = self._usable_folder(own_folder) or folder
            profile = self._usable_profile(own_profile, domain) or profile
        return RequestDefaults(folder, profile)

    def stored(self) -> Mapping[str, tuple[str | None, str | None]]:
        """Each media type's saved folder and profile, whether or not they still exist."""

        return {kind: self._saved(kind) for kind in self._domains}

    def variants(self, kind: str) -> Mapping[str, tuple[str | None, str | None]]:
        """The same of each variant of one media type."""

        self._domain(kind)
        return {variant: self._saved(kind, variant) for variant in self._variants.get(kind, ())}

    def set(
        self,
        kind: str,
        *,
        root_folder_key: str | None,
        profile_key: str | None,
        variant: str | None = None,
    ) -> None:
        """Save both choices of one media type or variant; None clears the one it names."""

        self._domain(kind, variant)
        root_folder_key, profile_key = self.validate_override(
            kind, root_folder_key=root_folder_key, profile_key=profile_key
        )
        # The store holds text only, so an empty value is a cleared choice.
        self._settings.set(_key(_FOLDER_SETTING, kind, variant), root_folder_key or "")
        self._settings.set(_key(_PROFILE_SETTING, kind, variant), profile_key or "")
        logger.info(
            "defaults for requested %s titles%s: root folder %s, quality profile %s",
            kind,
            "" if variant is None else f" ({variant})",
            root_folder_key or "unset",
            profile_key or "unset",
        )

    def validate_override(
        self, kind: str, *, root_folder_key: str | None, profile_key: str | None
    ) -> tuple[str | None, str | None]:
        """Check one folder and/or profile override against ``kind``'s quality domain."""

        domain = self._domain(kind)
        if root_folder_key is not None:
            root_folder_key = self._root_folders.get(root_folder_key).key
        if profile_key is not None:
            actual = self._profiles.get(profile_key).domain
            if actual != domain:
                raise ValueError(
                    f"quality profile {profile_key!r} belongs to domain {actual!r}, not {domain!r}"
                )
        return root_folder_key, profile_key

    def _domain(self, kind: str, variant: str | None = None) -> str:
        try:
            domain = self._domains[kind]
        except KeyError as error:
            raise LookupError(f"unknown media type: {kind!r}") from error
        if variant is not None and variant not in self._variants.get(kind, ()):
            raise LookupError(f"unknown variant of {kind!r}: {variant!r}")
        return domain

    def _saved(self, kind: str, variant: str | None = None) -> tuple[str | None, str | None]:
        return (
            self._settings.get(_key(_FOLDER_SETTING, kind, variant)) or None,
            self._settings.get(_key(_PROFILE_SETTING, kind, variant)) or None,
        )

    def _usable_folder(self, key: str | None) -> str | None:
        """``key`` while its folder exists."""

        if key is None:
            return None
        try:
            self._root_folders.get(key)
        except LookupError:
            return None
        return key

    def _usable_profile(self, key: str | None, domain: str) -> str | None:
        """``key`` while its profile exists and is of this domain."""

        if key is None:
            return None
        try:
            return key if self._profiles.get(key).domain == domain else None
        except LookupError:
            return None


def _key(prefix: str, kind: str, variant: str | None) -> str:
    return prefix + kind if variant is None else f"{prefix}{kind}.{variant}"
