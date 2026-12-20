"""Pin the Sonarr and Radarr v3 OpenAPI specs at the captured upstream versions.

Neither application serves its spec at runtime, so the pinned copies come from
each project's source tree at the exact tag the capture ran against. The
endpoint matrix in ``docs/compat-scope-capture.md`` is checked against these
files, which is what makes "the tools only use documented endpoints" a test
rather than a claim.

Usage: ``python3 tools/pin_upstream_openapi.py [SONARR_VERSION RADARR_VERSION]``
with versions defaulting to the ones the capture manifest records.
"""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

TARGET = Path("tests/fixtures/compat_scope/openapi")
SOURCES = {
    "sonarr": "https://raw.githubusercontent.com/Sonarr/Sonarr/v{version}/src/Sonarr.Api.V3/openapi.json",
    "radarr": "https://raw.githubusercontent.com/Radarr/Radarr/v{version}/src/Radarr.Api.V3/openapi.json",
}
DEFAULTS = {"sonarr": "4.0.19.2979", "radarr": "6.3.0.10514"}


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as response:
        return response.read()


def main() -> int:
    arguments = sys.argv[1:]
    if arguments and len(arguments) != len(DEFAULTS):
        print("usage: pin_upstream_openapi.py [SONARR_VERSION RADARR_VERSION]", file=sys.stderr)
        return 2
    versions = dict(zip(SOURCES, arguments, strict=True)) if arguments else dict(DEFAULTS)
    TARGET.mkdir(parents=True, exist_ok=True)
    provenance: dict[str, dict[str, str]] = {}
    for surface, template in SOURCES.items():
        url = template.format(version=versions[surface])
        raw = fetch(url)
        document = json.loads(raw)
        path = TARGET / f"{surface}-v3.json"
        # Two digests, because they answer different questions: `sha256` says
        # which upstream bytes this came from, and `file_sha256` lets anyone
        # check the reformatted copy actually committed here without refetching.
        local = json.dumps(document, indent=2, sort_keys=True) + "\n"
        _ = path.write_text(local)
        provenance[surface] = {
            "version": versions[surface],
            "source": url,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "file_sha256": hashlib.sha256(local.encode()).hexdigest(),
            "paths": str(len(document["paths"])),
        }
        print(f"{surface}: {len(document['paths'])} paths from {url}")
    _ = (TARGET / "provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
