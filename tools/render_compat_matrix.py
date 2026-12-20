"""Render the Phase 2 endpoint matrix from the captured ecosystem traffic.

The matrix in ``docs/compat-scope-capture.md`` is generated, never hand-written:
it is a projection of ``tests/fixtures/compat_scope/`` and a test fails when the
two drift. Re-run this after a re-capture and paste nothing — the test tells you
if the document is stale.

Usage: ``python3 tools/render_compat_matrix.py`` prints the markdown table.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

FIXTURES = Path("tests/fixtures/compat_scope")

# Which scenarios belong to which tool. ``signalr_blocked`` is an experiment,
# not a tool's own behaviour, so it stays out of the matrix.
TOOL_SCENARIOS: Mapping[str, tuple[str, ...]] = {
    "Overseerr": ("overseerr_connect", "overseerr_library", "overseerr_request"),
    "Bazarr": ("bazarr_connect", "bazarr_library_sync", "bazarr_signalr"),
    "Recyclarr": ("recyclarr_sync",),
    "Notifiarr": ("notifiarr_startup",),
}
# Scenarios the driver issues itself rather than a tool: a degradation
# experiment and the authentication probe no tool performs.
EXPERIMENTS = ("authentication", "signalr_blocked")


def load(scenario: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{scenario}.json").read_text())


def exchanges(scenario: str) -> Iterator[dict[str, Any]]:
    yield from load(scenario)["exchanges"]


def operation(entry: dict[str, Any]) -> tuple[str, str, int]:
    """One captured operation as (method, path, status).

    A WebSocket frame is folded onto its own upgrade path so the matrix carries
    one row per endpoint, with the frame traffic counted separately.
    """

    frame = entry.get("websocket")
    if frame is not None:
        return "WS", str(frame["path"]), 101
    request = entry["request"]
    return str(request["method"]), str(request["path"]), int(entry["response"]["status"])


def rows() -> list[tuple[str, str, str, str, str, str]]:
    collected: dict[tuple[str, str, str], dict[str, set[str]]] = {}
    for tool, names in TOOL_SCENARIOS.items():
        for name in names:
            for entry in exchanges(name):
                method, path, status = operation(entry)
                key = (tool, method, path)
                bucket = collected.setdefault(
                    key, {"surfaces": set(), "statuses": set(), "workflows": set()}
                )
                bucket["surfaces"].add(str(entry["surface"]))
                bucket["statuses"].add(str(status))
                bucket["workflows"].add(name.split("_", 1)[1])
    return [
        (
            tool,
            method,
            path,
            "+".join(sorted(bucket["surfaces"])),
            ", ".join(sorted(bucket["statuses"])),
            ", ".join(sorted(bucket["workflows"])),
        )
        for (tool, method, path), bucket in sorted(collected.items())
    ]


def table() -> str:
    lines = [
        "| Tool | Method | Path | Surfaces | Observed status | Needed by workflow |",
        "|---|---|---|---|---|---|",
    ]
    lines.extend(
        f"| {tool} | {method} | `{path}` | {surfaces} | {statuses} | {workflows} |"
        for tool, method, path, surfaces, statuses, workflows in rows()
    )
    return "\n".join(lines)


def main() -> int:
    print(table())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
