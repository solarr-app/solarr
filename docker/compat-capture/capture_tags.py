"""Capture tag assignment behavior on the pinned disposable Sonarr/Radarr hosts.

Start only sonarr/radarr from compose.yaml under a distinct compose project.
Use drive.seed_library first. No real library or external notifier is involved.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path


def request(
    base: str, key: str, method: str, path: str, payload: object = None
) -> tuple[int, object]:
    body = None if payload is None else json.dumps(payload).encode()
    call = urllib.request.Request(
        base + path,
        data=body,
        method=method,
        headers={"X-Api-Key": key, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(call, timeout=120) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def main() -> None:
    output = Path("tests/fixtures/compat_scope/tag_assignments")
    output.mkdir(parents=True, exist_ok=True)
    for surface, base, key, resource in (
        ("sonarr", "http://127.0.0.1:28989", "b" * 32, "series"),
        ("radarr", "http://127.0.0.1:27878", "c" * 32, "movie"),
    ):
        _, version = request(base, key, "GET", "/api/v3/system/status")
        status, tag = request(base, key, "POST", "/api/v3/tag", {"label": "assignment-capture"})
        assert status == 201, (status, tag)
        _, rows = request(base, key, "GET", f"/api/v3/{resource}")
        target = rows[0]
        path = f"/api/v3/{resource}/{target['id']}"
        exchanges = []
        for name, tags in (
            ("known", [tag["id"]]),
            ("omitted", None),
            ("empty", []),
            ("unknown", [999999]),
        ):
            _, current = request(base, key, "GET", path)
            payload = dict(current)
            if tags is None:
                payload.pop("tags", None)
            else:
                payload["tags"] = tags
            status, body = request(base, key, "PUT", path, payload)
            read_status, readback = request(base, key, "GET", path)
            exchanges.append(
                {
                    "case": name,
                    "request": {"method": "PUT", "path": path, "body": payload},
                    "response": {"status": status, "body": body},
                    "readback": {"status": read_status, "tags": readback.get("tags")},
                }
            )
            print(surface, name, status, readback.get("tags"), flush=True)
        _, current = request(base, key, "GET", path)
        request(base, key, "PUT", path, {**current, "tags": []})
        (output / f"{surface}.json").write_text(
            json.dumps(
                {
                    "surface": surface,
                    "version": version["version"],
                    "tag": tag,
                    "exchanges": exchanges,
                },
                indent=2,
            )
            + "\n"
        )


if __name__ == "__main__":
    main()
