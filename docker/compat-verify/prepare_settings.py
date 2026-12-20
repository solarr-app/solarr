"""Adjust stock-tool seed settings for the live compatibility topology."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: prepare_settings.py RUNTIME_DIR", file=sys.stderr)
        return 2
    path = Path(sys.argv[1]) / "overseerr" / "settings.json"
    document: Any = json.loads(path.read_text())
    document["sonarr"][0]["activeDirectory"] = "/library/tv"
    document["radarr"][0]["activeDirectory"] = "/library/movies"
    path.write_text(json.dumps(document, indent=2) + "\n")

    bazarr = Path(sys.argv[1]) / "bazarr" / "config" / "config.yaml"
    config = bazarr.read_text()
    disabled = "  enabled_providers: []"
    enabled = "  enabled_providers: [embeddedsubtitles]"
    if disabled in config:
        config = config.replace(disabled, enabled)
    elif enabled not in config:
        raise RuntimeError("Bazarr seed config has no editable enabled_providers setting")
    bazarr.write_text(config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
