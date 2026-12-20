"""Preseed the Phase 2 ecosystem capture stack's tool configuration.

Every tool in this stack is stock: none of them is patched. What they are given
is configuration, written before first start so the capture is reproducible and
so each tool points at the recording proxy rather than straight at Sonarr or
Radarr. Sonarr's and Radarr's own ``config.xml`` come from
``docker/capture/arr_conf.py``.

Stdlib only; runs on the host.
"""

from __future__ import annotations

import json
import os
import sys

SONARR_KEY = os.environ.get("SONARR_API_KEY", "b" * 32)
RADARR_KEY = os.environ.get("RADARR_API_KEY", "c" * 32)
OVERSEERR_KEY = os.environ.get("OVERSEERR_API_KEY", "d" * 32)
BAZARR_KEY = os.environ.get("BAZARR_API_KEY", "e" * 32)
NOTIFIARR_KEY = os.environ.get("NOTIFIARR_API_KEY", "f" * 32)

# Where the tools should look for each surface. The capture points them at the
# recording proxy; the slice 2.2 verification points them at Solarr's
# compatibility prefixes instead, which is the whole difference between the two
# stacks.
SONARR_HOST = os.environ.get("SONARR_TARGET_HOST", "recorder")
SONARR_PORT = int(os.environ.get("SONARR_TARGET_PORT", "8989"))
SONARR_BASE = os.environ.get("SONARR_TARGET_BASE", "")
RADARR_HOST = os.environ.get("RADARR_TARGET_HOST", "recorder")
RADARR_PORT = int(os.environ.get("RADARR_TARGET_PORT", "7878"))
RADARR_BASE = os.environ.get("RADARR_TARGET_BASE", "")
SONARR_URL = f"http://{SONARR_HOST}:{SONARR_PORT}{SONARR_BASE}"
RADARR_URL = f"http://{RADARR_HOST}:{RADARR_PORT}{RADARR_BASE}"


def overseerr_settings() -> str:
    """Overseerr merges its stored settings over its defaults, so this is partial.

    ``public.initialized`` is what skips the setup wizard; the API key is what
    lets the driver use Overseerr's own API to make Overseerr talk to Sonarr and
    Radarr itself.
    """

    return json.dumps(
        {
            "main": {
                "apiKey": OVERSEERR_KEY,
                "applicationTitle": "Overseerr (capture)",
                "applicationUrl": "http://overseerr:5055",
                "csrfProtection": False,
                "defaultPermissions": 32,
            },
            "public": {"initialized": True},
            "sonarr": [
                {
                    "id": 0,
                    "name": "capture-sonarr",
                    "hostname": SONARR_HOST,
                    "port": SONARR_PORT,
                    "apiKey": SONARR_KEY,
                    "useSsl": False,
                    "baseUrl": SONARR_BASE,
                    "activeProfileId": 1,
                    "activeProfileName": "Any",
                    "activeDirectory": "/tv",
                    "activeLanguageProfileId": 1,
                    "tags": [],
                    "is4k": False,
                    "isDefault": True,
                    "enableSeasonFolders": True,
                    "syncEnabled": True,
                    "preventSearch": False,
                }
            ],
            "radarr": [
                {
                    "id": 0,
                    "name": "capture-radarr",
                    "hostname": RADARR_HOST,
                    "port": RADARR_PORT,
                    "apiKey": RADARR_KEY,
                    "useSsl": False,
                    "baseUrl": RADARR_BASE,
                    "activeProfileId": 1,
                    "activeProfileName": "Any",
                    "activeDirectory": "/movies",
                    "minimumAvailability": "released",
                    "tags": [],
                    "is4k": False,
                    "isDefault": True,
                    "syncEnabled": True,
                    "preventSearch": False,
                }
            ],
        },
        indent=2,
    )


def bazarr_config() -> str:
    """Bazarr's YAML config, hand-written so the stack needs no YAML dependency."""

    return "\n".join(
        (
            "auth:",
            f"  apikey: {BAZARR_KEY}",
            "  type: null",
            "general:",
            "  ip: 0.0.0.0",
            "  port: 6767",
            "  base_url: ''",
            "  use_sonarr: true",
            "  use_radarr: true",
            "  auto_update: false",
            "  update_restart: false",
            "  serie_default_enabled: true",
            "  movie_default_enabled: true",
            "  enabled_providers: []",
            "sonarr:",
            f"  ip: {SONARR_HOST}",
            f"  port: {SONARR_PORT}",
            f"  apikey: {SONARR_KEY}",
            f"  base_url: {SONARR_BASE or '/'}",
            "  ssl: false",
            "  full_update: Manually",
            "  only_monitored: false",
            "radarr:",
            f"  ip: {RADARR_HOST}",
            f"  port: {RADARR_PORT}",
            f"  apikey: {RADARR_KEY}",
            f"  base_url: {RADARR_BASE or '/'}",
            "  ssl: false",
            "  full_update: Manually",
            "  only_monitored: false",
            "",
        )
    )


def notifiarr_config() -> str:
    """Notifiarr's client config.

    The client is useless without a Notifiarr.com account key; the value here is
    a placeholder unless ``NOTIFIARR_API_KEY`` names a real one. Either way the
    client performs its own startup check against every configured *arr, which
    is the connection evidence this capture wants.
    """

    return "\n".join(
        (
            f'api_key = "{NOTIFIARR_KEY}"',
            'bind_addr = "0.0.0.0:5454"',
            'log_file = "/config/notifiarr.log"',
            "quiet = false",
            "debug = true",
            "",
            "[[sonarr]]",
            '  name = "capture-sonarr"',
            f'  url = "{SONARR_URL}"',
            f'  api_key = "{SONARR_KEY}"',
            "",
            "[[radarr]]",
            '  name = "capture-radarr"',
            f'  url = "{RADARR_URL}"',
            f'  api_key = "{RADARR_KEY}"',
            "",
        )
    )


def write(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        _ = handle.write(content)


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: seed.py RUNTIME_DIR", file=sys.stderr)
        return 2
    runtime = sys.argv[1]
    for relative in ("media/tv", "media/movies", "out", "recyclarr"):
        os.makedirs(os.path.join(runtime, relative), exist_ok=True)
    write(os.path.join(runtime, "overseerr", "settings.json"), overseerr_settings())
    write(os.path.join(runtime, "bazarr", "config", "config.yaml"), bazarr_config())
    write(os.path.join(runtime, "notifiarr", "notifiarr.conf"), notifiarr_config())
    print(f"seeded overseerr, bazarr, and notifiarr config under {runtime}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
