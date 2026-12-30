"""Native API response and request models for plugin instances."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class PluginManifestResponse(BaseModel):
    """One installed plugin, as its manifest declares itself."""

    plugin_id: str
    kind: str
    display_name: str | None
    contract_version: int
    implementation_version: str
    config_schema_version: int
    capabilities: list[str]
    configuration_schema: dict[str, Any] = Field(
        description=(
            "The plugin's configuration as a JSON Schema 2020-12 object: string "
            "properties in the order a form asks for them, with title, description, "
            "examples, default, writeOnly for secrets, oneOf/const for choices and "
            "media_kind for a field only one media kind uses."
        )
    )


class PluginInstanceResponse(BaseModel):
    """One configured instance of a plugin, and how the host is holding it.

    ``configuration`` is the host's normalized configuration with every
    manifest-declared secret field masked; the stored secret is never read
    back, so a client that redisplays this document cannot leak one.
    """

    id: int | None
    key: str
    name: str
    plugin_id: str
    plugin_display_name: str | None = Field(
        description="What the instance's plugin calls itself; null when it names nothing "
        "or is no longer installed."
    )
    config_schema_version: int
    configuration: dict[str, str]
    enabled: bool
    provenance: str | None
    notification_events: list[str] | None = None
    tag_ids: list[int] = Field(default_factory=list[int])
    status: str
    message: str


class IndexerStatusResponse(BaseModel):
    """One indexer's failure back-off (ADR-0059).

    ``disabled_until`` stays set after the period passes, until the indexer
    next answers; ``disabled`` is whether it is skipped now.
    """

    key: str
    name: str
    disabled: bool
    escalation_level: int
    initial_failure: str | None
    most_recent_failure: str | None
    disabled_until: str | None


class InstanceTestResponse(BaseModel):
    """Whether a candidate configuration reached what it configures."""

    ok: bool
    message: str
