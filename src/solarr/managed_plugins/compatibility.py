"""Whether a plugin's new definitions still accept the connections saved for its old ones.

Pure functions over what inspection reported; nothing is loaded here.
"""

from collections.abc import Sequence

from solarr.managed_plugins.installer import ProvidedPlugin


def stranded(old: Sequence[ProvidedPlugin], new: Sequence[ProvidedPlugin]) -> tuple[str, ...]:
    """Why connections saved for the `old` definitions would stop working with the `new` ones.

    One reason per problem; empty when the new definitions accept every saved connection.
    """
    after = {item.manifest.plugin_id: item for item in new}
    reasons: list[str] = []
    for before in old:
        plugin_id = before.manifest.plugin_id
        item = after.get(plugin_id)
        if item is None:
            reasons.append(f"{plugin_id} is no longer provided")
            continue
        if item.manifest.kind != before.manifest.kind:
            reasons.append(
                f"{plugin_id} is now a {item.manifest.kind}, not a {before.manifest.kind}"
            )
            continue
        was, now = before.manifest.config_schema_version, item.manifest.config_schema_version
        if now < was:
            reasons.append(
                f"{plugin_id} lowers its settings version from {was} to {now};"
                " `solarr plugin rollback` returns to the version installed before"
            )
        elif now > was:
            if not item.converts:
                reasons.append(
                    f"{plugin_id} raises its settings version from {was} to {now}"
                    " without a way to convert saved settings"
                )
        else:
            reasons += _changed_fields(plugin_id, before, item)
    return tuple(reasons)


def _changed_fields(plugin_id: str, before: ProvidedPlugin, after: ProvidedPlugin) -> list[str]:
    """What the same settings version changed that saved settings would not satisfy."""
    old = {field.name: field for field in before.manifest.configuration}
    new = {field.name: field for field in after.manifest.configuration}
    reasons = [f"{plugin_id} drops the setting {name!r}" for name in old if name not in new]
    for name, field in new.items():
        if name not in old:
            if field.required:
                reasons.append(f"{plugin_id} needs a new setting {name!r}")
            continue
        if field.required and not old[name].required:
            reasons.append(f"{plugin_id} makes the setting {name!r} required")
        if old[name].secret and not field.secret:
            reasons.append(f"{plugin_id} no longer keeps {name!r} secret")
    return reasons
