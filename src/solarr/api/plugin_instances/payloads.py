"""Native JSON payload projections for plugin instances."""

from __future__ import annotations

from solarr_plugin_api import PluginManifest


def plugin_manifest_payload(manifest: PluginManifest) -> dict[str, object]:
    return {
        "plugin_id": manifest.plugin_id,
        "kind": manifest.kind,
        "contract_version": manifest.contract_version,
        "implementation_version": manifest.implementation_version,
        "config_schema_version": manifest.config_schema_version,
        "capabilities": sorted(manifest.capabilities),
        "display_name": manifest.display_name,
        "configuration_schema": plugin_configuration_schema(manifest),
    }


def plugin_configuration_schema(manifest: PluginManifest) -> dict[str, object]:
    """A plugin's configuration as a JSON Schema (2020-12) object (ADR-0065).

    The plugin declares typed ``ConfigField`` values; this is the one place
    they become the standard shape any client can render a form from. Every
    value is non-blank text, unknown fields are refused, and a secret is
    ``writeOnly`` because the host never sends it back. ``properties`` lists
    fields in manifest order, which is the order a form asks for them. The
    schema describes a complete configuration; an edit that keeps a stored
    secret omits it, and rules between fields stay the plugin factory's.
    """

    properties: dict[str, object] = {}
    for config_field in manifest.configuration:
        # Non-blank, as ``normalize_configuration`` requires: some character
        # that is not whitespace.
        prop: dict[str, object] = {"type": "string", "minLength": 1, "pattern": r"\S"}
        if config_field.label is not None:
            prop["title"] = config_field.label
        if config_field.help is not None:
            prop["description"] = config_field.help
        if config_field.example is not None:
            prop["examples"] = [config_field.example]
        if config_field.default is not None:
            prop["default"] = config_field.default
        if config_field.suggested is not None:
            # An annotation of our own: JSON Schema's ``default`` is what a
            # blank field means, and this is not.
            prop["suggested"] = config_field.suggested
        if config_field.media_kind:
            # An annotation of our own, as ``suggested`` is.
            prop["media_kind"] = config_field.media_kind
        if config_field.secret:
            prop["writeOnly"] = True
        if config_field.choices:
            prop["oneOf"] = [
                {"const": choice.value, "title": choice.label} for choice in config_field.choices
            ]
        properties[config_field.name] = prop
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": properties,
        "required": [field.name for field in manifest.configuration if field.required],
        "additionalProperties": False,
    }
