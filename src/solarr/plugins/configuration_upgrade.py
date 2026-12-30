"""Bring one stored connection's settings to its plugin's settings version (ADR-0082).

At start a connection saved under an older version of its plugin's settings is
converted by the plugin's own function, which runs in a child
(``run_upgrade``); one saved under a newer version, after a rollback, gets the
settings kept from before the update back. Either result is validated against
the plugin's fields before anything is stored.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import quote, quote_plus

from solarr.log_text import may_be_secret, redact_credentials, strip_urls
from solarr.plugins.discovery import UpgradeFailed, run_upgrade
from solarr.plugins.registry import ConfigurationError, PluginRegistry
from solarr.storage.plugins import PluginInstance, PluginInstanceStore

#: How every refusal ends: nothing else brings the connection back.
_AGAIN = "enter its settings again"


def current_configuration(
    registry: PluginRegistry[Any],
    store: PluginInstanceStore,
    instance: PluginInstance,
    *,
    timeout: float = 15.0,
) -> tuple[int, dict[str, str]]:
    """The installed plugin's settings version and ``instance``'s settings in it.

    Unchanged when the versions agree; converted when the stored ones are
    older; the kept copy when they are newer. Raises ``ConfigurationError``
    when none of these applies, and ``LookupError`` when the plugin is not
    installed. Nothing is stored here.
    """

    plugin_id = instance.plugin_id
    version = registry.manifest(plugin_id).config_schema_version
    stored = instance.config_schema_version
    if stored == version:
        return version, dict(instance.configuration)
    if stored > version:
        try:
            kept = store.kept(instance.key, plugin_id, version)
        except (TypeError, ValueError):
            raise ConfigurationError(
                f"its settings are version {stored} and the plugin uses version {version},"
                f" but the version {version} settings kept from before the update cannot be"
                f" read; {_AGAIN}"
            ) from None
        if kept is None:
            raise ConfigurationError(
                f"its settings are version {stored} and the plugin uses version {version},"
                f" but no version {version} settings were kept; {_AGAIN}"
            )
        return version, _validated(registry, instance, kept)
    upgrade = registry.upgrade(plugin_id)
    if upgrade is None:
        raise ConfigurationError(
            f"the plugin cannot convert version {stored} settings to version {version}; {_AGAIN}"
        )
    try:
        converted = run_upgrade(upgrade, stored, instance.configuration, timeout)
    except UpgradeFailed as error:
        reason = _redacted(str(error), instance.configuration)
        raise ConfigurationError(
            f"converting its settings from version {stored} to {version} failed: {reason}; {_AGAIN}"
        ) from None
    return version, _validated(registry, instance, converted)


def _validated(
    registry: PluginRegistry[Any], instance: PluginInstance, configuration: Mapping[str, str]
) -> dict[str, str]:
    try:
        return registry.normalize_configuration(instance.plugin_id, configuration)
    except ConfigurationError as error:
        # The refusal names fields, which the plugin's answer chose.
        reason = _redacted(str(error), instance.configuration)
        raise ConfigurationError(
            f"the plugin's settings are not valid: {reason}; {_AGAIN}"
        ) from None


def _redacted(text: str, configuration: Mapping[str, str]) -> str:
    """``text`` without any stored value that could be a secret, not only the secret ones.

    Settings of another version cannot be classified, so any of them may be a
    secret (ADR-0082); a message quoting them is shown only without them. Values
    no credential looks like, such as ``5`` or ``true``, stay: removing them
    would garble every number and word they occur in.
    """

    forms: set[str] = set()
    for value in configuration.values():
        if not may_be_secret(value):
            continue
        for form in (value, value.strip(), repr(value)[1:-1], quote(value), quote_plus(value)):
            if form.strip():
                forms.add(form)
    for form in sorted(forms, key=len, reverse=True):
        text = text.replace(form, "********")
    return strip_urls(redact_credentials(text)).strip()
