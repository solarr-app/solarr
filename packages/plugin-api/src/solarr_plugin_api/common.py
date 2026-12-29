"""Kind-neutral values shared by every plugin contract."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol

INDEXER_KIND = "indexer"
DOWNLOAD_CLIENT_KIND = "download-client"
METADATA_PROVIDER_KIND = "metadata-provider"
NOTIFIER_KIND = "notifier"
MEDIA_SERVER_KIND = "media-server"


def non_blank(value: str, name: str) -> None:
    if not value.strip():
        raise ValueError(f"{name} must be non-blank")


@dataclass(frozen=True, slots=True)
class ConfigChoice:
    """One value a configuration field accepts, and the words a person picks it by."""

    value: str
    label: str

    def __post_init__(self) -> None:
        non_blank(self.value, "configuration choice value")
        non_blank(self.label, "configuration choice label")


@dataclass(frozen=True, slots=True)
class ConfigField:
    """One normalized adapter configuration field.

    ``name`` is the stable key the configuration is stored under. The
    presentation fields say what a person is being asked for in the plugin's
    own words, because only the plugin knows that its ``url`` is a Jellyfin
    server address and not an indexer's: ``label`` names the field, ``help``
    says what it is for, ``example`` shows the shape of a value, and
    ``default`` is what the plugin uses when an optional field is left out.
    ``suggested`` is a value a form starts a *new* instance with, for an
    optional field most people want set and may still clear.
    ``choices`` lists the values a person picks from; the plugin's factory
    still decides what it accepts. Every one is optional, so a plugin that
    declares none is still configurable by name.
    ``answer_timeout`` marks the field that holds how many seconds the
    service may take to answer. A value above the host's own limit for a
    search, a feed read or a probe raises that limit, up to the host's
    maximum; a lower one leaves it alone.
    ``media_kind`` names the one media kind a field is for, so a form can
    leave it out while the host runs without that kind.
    """

    name: str
    required: bool = True
    secret: bool = False
    destination_fields: tuple[str, ...] = ()
    label: str | None = field(default=None, kw_only=True)
    help: str | None = field(default=None, kw_only=True)
    example: str | None = field(default=None, kw_only=True)
    default: str | None = field(default=None, kw_only=True)
    suggested: str | None = field(default=None, kw_only=True)
    choices: tuple[ConfigChoice, ...] = field(default=(), kw_only=True)
    answer_timeout: bool = field(default=False, kw_only=True)
    media_kind: str = field(default="", kw_only=True)

    def __post_init__(self) -> None:
        non_blank(self.name, "configuration field name")
        for text, what in (
            (self.label, "label"),
            (self.help, "help"),
            (self.example, "example"),
            (self.default, "default"),
            (self.suggested, "suggestion"),
        ):
            if text is not None:
                non_blank(text, f"configuration field {what}")
        if self.default is not None and (self.required or self.secret):
            raise ValueError("only optional non-secret fields may declare a default")
        if self.suggested is not None and (
            self.required or self.secret or self.default is not None
        ):
            raise ValueError(
                "only optional non-secret fields without a default may suggest a value"
            )
        if self.choices:
            if self.secret:
                raise ValueError("secret fields may not declare choices")
            values = [choice.value for choice in self.choices]
            if len(values) != len(set(values)):
                raise ValueError("configuration choice values must be unique")
            if self.default is not None and self.default not in values:
                raise ValueError("a default must be one of the field's choices")
            # A form shows a closed field as one of its values, so an optional
            # one must say which value leaving it alone means.
            if not self.required and self.default is None:
                raise ValueError("an optional field with choices must declare a default")
        if self.answer_timeout and self.secret:
            raise ValueError("a secret field may not be the answer timeout")
        if self.destination_fields and not self.secret:
            raise ValueError("only secret fields may declare destinations")
        if len(self.destination_fields) != len(set(self.destination_fields)):
            raise ValueError("secret destination fields must be unique")
        for destination in self.destination_fields:
            non_blank(destination, "secret destination field")


@dataclass(frozen=True, slots=True)
class PluginManifest:
    """Static identity and compatibility information for installed code.

    The manifest carries its contract kind but does not police it: any
    non-blank name is accepted so a future kind needs no contract change, and
    each kind-specific definition type validates that its manifest names the
    kind it advertises (ADR-0021 Decision 1). ``kind`` is required so no
    definition declares its kind by omission. ``display_name`` is what a person
    picks the plugin by ("Newznab"); ``plugin_id`` stays the stable identity
    logs and stored instances use. ``capabilities`` are read
    case-insensitively and kept stripped and case-folded, as
    ``Release.protocol`` is, so a client declaring ``"Torrent"`` accepts a
    ``"torrent"`` release (contract version 1).
    """

    plugin_id: str
    contract_version: int
    implementation_version: str
    config_schema_version: int
    capabilities: frozenset[str]
    configuration: tuple[ConfigField, ...]
    kind: str = field(kw_only=True)
    display_name: str | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        non_blank(self.plugin_id, "plugin ID")
        if self.display_name is not None:
            non_blank(self.display_name, "plugin display name")
        non_blank(self.implementation_version, "implementation version")
        non_blank(self.kind, "plugin kind")
        object.__setattr__(
            self, "capabilities", frozenset(name.strip().casefold() for name in self.capabilities)
        )
        if self.contract_version < 1 or self.config_schema_version < 1:
            raise ValueError("contract and configuration-schema versions must be positive")
        names = tuple(field.name for field in self.configuration)
        if len(names) != len(set(names)):
            raise ValueError("configuration field names must be unique")
        fields = {field.name: field for field in self.configuration}
        for config_field in self.configuration:
            for destination in config_field.destination_fields:
                if destination not in fields or fields[destination].secret:
                    raise ValueError("secret destinations must name existing non-secret fields")


class ConfigurationUpgrade(Protocol):
    """Convert a connection's stored settings to the plugin's configuration-schema version.

    A definition's optional ``upgrade_configuration``. Solarr calls it at start
    for each stored connection whose settings were saved under an older
    ``config_schema_version``, with that version and those settings, secrets
    included, and stores what it returns in their place once the result fits the
    plugin's current fields. It runs in a process of its own under a time limit,
    so it must be importable at module level, like the factory, and do no
    network work. Raise ``ValueError`` when the settings cannot be converted:
    the connection then waits for its settings to be entered again, and the old
    ones are kept (additive, contract version 1).
    """

    def __call__(
        self, from_version: int, configuration: Mapping[str, str], /
    ) -> Mapping[str, str]: ...


@dataclass(frozen=True, slots=True)
class ProbeResult:
    """Bounded connectivity result with no transport-specific exception type."""

    ok: bool
    message: str
