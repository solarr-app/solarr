"""The root folder and quality profile a requested title is added with.

One pair per media type, named by its ``MetadataKind`` value and saved for the
whole host. A requester never chooses or sees either; until both are set and
still exist, the media type cannot be requested. A variant of a media type may
have a pair of its own, each choice of which stands in for the type's when it
can be used; it never decides whether the type can be requested.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from threading import Lock
from typing import Protocol

from solarr.accounts.service import (
    MAX_WEEKLY_LIMIT,
    AllowanceChoice,
    RequestAllowance,
    Unstated,
)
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
    "RequesterAllowanceDefaults",
    "requests_saved_on",
]

logger = logging.getLogger(__name__)

REQUESTS_ENABLED_SETTING = "requests.enabled"
_FOLDER_SETTING = "requests.root_folder."
_PROFILE_SETTING = "requests.profile."
_DEFAULT_ALLOWANCE_SETTING = "requests.default_allowance."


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


def _allowance_allowed_key(kind: str) -> str:
    return f"{_DEFAULT_ALLOWANCE_SETTING}{kind}.allowed"


def _allowance_limit_key(kind: str) -> str:
    return f"{_DEFAULT_ALLOWANCE_SETTING}{kind}.weekly_limit"


def _parse_stored_limit(raw: str | None, fallback: int | None) -> int | None:
    if raw is None:
        return fallback
    if raw == "":
        return None
    try:
        parsed = int(raw)
    except ValueError:
        return fallback
    return parsed if 1 <= parsed <= MAX_WEEKLY_LIMIT else fallback


class RequesterAllowanceDefaults:
    """Host-wide default request allowances per media kind (ADR-0102).

    Stored in ``host_settings`` keyed by ``MetadataKind`` value, falling back to
    built-in ``REQUEST_DEFAULTS`` when a key was never saved. Held in memory once
    loaded and updated on commit inside the write lock so listing users never
    multiplies SQLite reads.
    """

    def __init__(
        self,
        settings: SettingValues,
        writes: WriteCoordinator,
        fallbacks: Mapping[str, RequestAllowance],
        updated: Callable[[], None] = lambda: None,
    ) -> None:
        self._settings = settings
        self._writes = writes
        self._fallbacks = dict(fallbacks)
        self._updated = updated
        self._lock = Lock()
        self._cached: Mapping[str, RequestAllowance] = self._load_all()

    def _load_all(self) -> dict[str, RequestAllowance]:
        loaded: dict[str, RequestAllowance] = {}
        for kind, fallback in self._fallbacks.items():
            raw_allowed = self._settings.get(_allowance_allowed_key(kind))
            allowed = fallback.allowed if raw_allowed is None else raw_allowed == "true"
            weekly_limit = _parse_stored_limit(
                self._settings.get(_allowance_limit_key(kind)), fallback.weekly_limit
            )
            loaded[kind] = RequestAllowance(kind, allowed, weekly_limit)
        return loaded

    def get(self, kind: str) -> RequestAllowance:
        try:
            return self._cached[kind]
        except KeyError as error:
            raise LookupError(f"unknown media type: {kind!r}") from error

    def for_kinds(self, kinds: Sequence[str]) -> tuple[RequestAllowance, ...]:
        snapshot = self._cached
        return tuple(snapshot[kind] for kind in kinds if kind in snapshot)

    def all_limits(self) -> Mapping[str, int | None]:
        """Every known kind (disabled included) with its current host default limit."""

        return {kind: entry.weekly_limit for kind, entry in self._cached.items()}

    def set(self, choices: Sequence[RequestAllowance | AllowanceChoice]) -> None:
        """Atomically save host default allowances for one or more media kinds."""

        if not choices:
            raise ValueError("choose at least one media type to update")
        named: set[str] = set()
        for entry in choices:
            if entry.kind not in self._fallbacks:
                raise LookupError(f"unknown media type: {entry.kind!r}")
            if entry.kind in named:
                raise ValueError("a media type may be listed once")
            limit = entry.weekly_limit
            if isinstance(limit, int) and not 1 <= limit <= MAX_WEEKLY_LIMIT:
                raise ValueError(f"a weekly limit is 1 to {MAX_WEEKLY_LIMIT}, or null for no limit")
            named.add(entry.kind)

        def save() -> list[RequestAllowance]:
            updated_map = dict(self._cached)
            saved_entries: list[RequestAllowance] = []
            for entry in choices:
                current = updated_map[entry.kind]
                limit = (
                    current.weekly_limit
                    if isinstance(entry.weekly_limit, Unstated)
                    else entry.weekly_limit
                )
                resolved = RequestAllowance(entry.kind, entry.allowed, limit)
                self._settings.set(
                    _allowance_allowed_key(entry.kind), "true" if resolved.allowed else "false"
                )
                self._settings.set(
                    _allowance_limit_key(entry.kind),
                    "" if resolved.weekly_limit is None else str(resolved.weekly_limit),
                )
                updated_map[entry.kind] = resolved
                saved_entries.append(resolved)
            frozen = dict(updated_map)
            if not after_commit(lambda: self._apply(frozen)):
                self._apply(frozen)
            return saved_entries

        with self._lock:
            saved = self._writes.run(save)
        summary = ", ".join(
            f"{entry.kind}={'off' if not entry.allowed else (entry.weekly_limit or 'unlimited')}"
            for entry in saved
        )
        logger.info("default request allowances updated: %s", summary)
        self._updated()

    def _apply(self, next_map: Mapping[str, RequestAllowance]) -> None:
        self._cached = next_map
