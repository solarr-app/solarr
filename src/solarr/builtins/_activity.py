"""What the bounded media-server adapters hold in common."""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast

from solarr_plugin_api import ConfigChoice, ConfigField

REQUEST_TIMEOUT = 10.0
# A scan's budget grows with the pages it must fetch, from a base for the first
# requests up to a hard ceiling (ADR-0053 bounds total elapsed time, not a
# fixed figure). Scans share the single generic job worker, so the ceiling
# stays low.
SCAN_BASE_TIMEOUT = 60.0
SCAN_PAGE_ALLOWANCE = 2.0
SCAN_TIMEOUT_LIMIT = 180.0
RESPONSE_LIMIT = 4 * 1024 * 1024
MAX_PAGES = 200
MAX_ITEMS = 100_000
MAX_USERS = 100

JsonObject = dict[str, object]


def json_object(value: object) -> JsonObject | None:
    return cast(JsonObject, value) if isinstance(value, dict) else None


def text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def update_library_field(help_text: str) -> ConfigField:
    return ConfigField(
        "update_library",
        False,
        label="Update library",
        help=help_text,
        choices=(ConfigChoice("no", "Off"), ConfigChoice("yes", "After each change")),
        default="no",
    )


def updates_enabled(configuration: Mapping[str, str]) -> bool:
    choice = configuration.get("update_library", "no")
    if choice not in ("yes", "no"):
        raise ValueError("update library must be yes or no")
    return choice == "yes"
