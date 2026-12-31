"""Media-server activity values, independent of host cleanup policy, and library updates."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol, cast, runtime_checkable

from .common import MEDIA_SERVER_KIND, ConfigurationUpgrade, PluginManifest, ProbeResult, non_blank
from .metadata_provider import MetadataIdentifier

QuickConnectState = Literal["pending", "authenticated", "expired"]


@dataclass(frozen=True, slots=True)
class MediaServerUser:
    """One user account on a media server, identified by its stable server ID."""

    id: str
    username: str
    disabled: bool = False

    def __post_init__(self) -> None:
        non_blank(self.id, "media server user ID")
        non_blank(self.username, "media server username")
        _bool_value(self.disabled, "media server user disabled state")


@dataclass(frozen=True, slots=True)
class QuickConnectChallenge:
    """A pending Quick Connect pairing request; ``secret`` stays on the host."""

    secret: str = field(repr=False)
    code: str

    def __post_init__(self) -> None:
        non_blank(self.secret, "Quick Connect secret")
        non_blank(self.code, "Quick Connect code")


@dataclass(frozen=True, slots=True)
class ActivityItem:
    """One remote member. Empty locator means an undivided work.

    ``watched=None`` means any account's activity is unknown. An adapter may
    repeat an external id at distinct locators for a multi-item file.
    """

    id: str
    locator: tuple[int, ...]
    watched: bool | None
    added: datetime | None
    keep: bool = False

    def __post_init__(self) -> None:
        non_blank(self.id, "activity item ID")
        locator = _tuple_value(self.locator, "activity item locator")
        if any(isinstance(part, bool) or not isinstance(part, int) or part < 0 for part in locator):
            raise ValueError("activity item locator parts cannot be negative")
        _nullable_bool(self.watched, "activity item watched state")
        if self.added is not None and self.added.tzinfo is None:
            raise ValueError("activity item added instant must be timezone-aware")
        _bool_value(self.keep, "activity item keep state")


@dataclass(frozen=True, slots=True)
class ActivityTarget:
    """An external work and all members, with no host eligibility decision."""

    id: str
    kind: str
    identifiers: tuple[MetadataIdentifier, ...]
    items: tuple[ActivityItem, ...]
    watched: bool | None
    added: datetime | None
    keep: bool = False

    def __post_init__(self) -> None:
        non_blank(self.id, "activity target ID")
        non_blank(self.kind, "activity target kind")
        if self.kind not in {"movie", "series", "audiobook"}:
            raise ValueError("activity target kind must be movie, series or audiobook")
        _tuple_value(self.identifiers, "activity target identifiers")
        _tuple_value(self.items, "activity target items")
        _nullable_bool(self.watched, "activity target watched state")
        if self.added is not None and self.added.tzinfo is None:
            raise ValueError("activity target added instant must be timezone-aware")
        _bool_value(self.keep, "activity target keep state")
        expected_locator_size = 2 if self.kind == "series" else 0
        if any(len(item.locator) != expected_locator_size for item in self.items):
            raise ValueError("activity item locator does not match its target kind")
        locators = tuple(item.locator for item in self.items)
        if len(locators) != len(set(locators)):
            raise ValueError("activity item locators must be unique within a target")
        identifier_namespaces = tuple(item.namespace.casefold() for item in self.identifiers)
        if len(identifier_namespaces) != len(set(identifier_namespaces)):
            raise ValueError("activity target identifier namespaces must be unique")


@dataclass(frozen=True, slots=True)
class ActivitySnapshot:
    """Complete inventory with explicit all-account scope, including disabled users."""

    observed_at: datetime
    user_ids: tuple[str, ...]
    targets: tuple[ActivityTarget, ...]

    def __post_init__(self) -> None:
        if self.observed_at.tzinfo is None:
            raise ValueError("activity snapshot observation must be timezone-aware")
        _tuple_value(self.user_ids, "activity snapshot user IDs")
        _tuple_value(self.targets, "activity snapshot targets")
        if not self.user_ids:
            raise ValueError("activity snapshot requires at least one user")
        if any(not user_id.strip() for user_id in self.user_ids):
            raise ValueError("activity snapshot user IDs must be non-blank")
        if len(self.user_ids) != len(set(self.user_ids)):
            raise ValueError("activity snapshot user IDs must be unique")
        target_ids = tuple(target.id for target in self.targets)
        if len(target_ids) != len(set(target_ids)):
            raise ValueError("activity snapshot target IDs must be unique")


class MediaServer(Protocol):
    def probe(self) -> ProbeResult: ...

    def snapshot(self) -> ActivitySnapshot: ...


@runtime_checkable
class LibraryUpdatingMediaServer(Protocol):
    """Optional capability: look again at folders whose files Solarr changed.

    The host calls it for a server whose manifest names ``library-update`` and
    the title's kind (``movie``, ``series`` or ``audiobook``).
    """

    def update_library(self, paths: tuple[str, ...]) -> tuple[str, ...]:
        """Ask the server to read these title folders again.

        ``paths`` are absolute and as Solarr sees them; several imports close
        together arrive as one call. Do not wait for the server to finish
        reading. Return the paths the server cannot take now, such as those of a
        library it is scanning: the host asks again later with these. Return
        none when it took them all, or when the connection's settings leave
        updates off. After an exception the host asks again with every path.
        """
        ...


@runtime_checkable
class AuthenticatingMediaServer(Protocol):
    """Optional capability: list users and verify credentials against the server.

    The host calls it for a server whose manifest names ``user-auth``.
    """

    def list_users(self) -> tuple[MediaServerUser, ...]:
        """Return every account on the server, including disabled ones."""
        ...

    def authenticate_user(self, username: str, password: str) -> MediaServerUser | None:
        """Verify credentials; return ``None`` if refused or disabled, raise on server failure."""
        ...


@runtime_checkable
class QuickConnectMediaServer(Protocol):
    """Optional capability: passwordless Quick Connect sign-in.

    The host calls it for a server whose manifest names ``quick-connect``.
    """

    def quick_connect_enabled(self) -> bool:
        """Whether Quick Connect is enabled on the server."""
        ...

    def start_quick_connect(self) -> QuickConnectChallenge:
        """Start a new pairing challenge and return its secret and display code."""
        ...

    def check_quick_connect(self, secret: str) -> QuickConnectState:
        """Check a pairing request: ``pending``, ``authenticated``, or ``expired``."""
        ...

    def complete_quick_connect(self, secret: str) -> MediaServerUser | None:
        """Exchange an approved secret for its user, or ``None`` if refused or disabled."""
        ...


class MediaServerFactory(Protocol):
    """Build an adapter from its normalized configuration.

    Raise ``ValueError`` to refuse a setting: its message is shown to the
    person configuring the plugin, with secret values redacted, so state what
    is wrong without repeating the value. Any other exception is reported only
    as a generic activation failure.
    """

    def __call__(self, configuration: Mapping[str, str], /) -> MediaServer: ...


@dataclass(frozen=True, slots=True)
class MediaServerDefinition:
    manifest: PluginManifest
    factory: MediaServerFactory
    upgrade_configuration: ConfigurationUpgrade | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        if self.manifest.kind != MEDIA_SERVER_KIND:
            raise ValueError("MediaServer definitions require a media-server manifest")


def _tuple_value(value: object, name: str) -> tuple[object, ...]:
    if not isinstance(value, tuple):
        raise TypeError(f"{name} must be a tuple")
    return cast(tuple[object, ...], value)


def _nullable_bool(value: object, name: str) -> None:
    if value is not None and value is not True and value is not False:
        raise TypeError(f"{name} must be boolean or null")


def _bool_value(value: object, name: str) -> None:
    if not isinstance(value, bool):
        raise TypeError(f"{name} must be boolean")
