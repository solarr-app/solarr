"""The reads every ecosystem tool performs before it will talk to us.

Phase 2 slice 2.2 ("does it connect"). The slice 2.0 capture
(`docs/compat-scope-capture.md`) shows exactly what the four tools ask for
before they consider a server usable: `system/status` above all, then
`rootfolder`, `tag`, and the profile and quality-definition collections.

What is left here is answered empty on purpose: this module answers what Solarr
actually knows rather than inventing plausible content, and an empty health
collection is a true statement about a host with no health problems. The
contract test in `tests/test_compat_replay.py` records each operation as owed,
so none of them can be quietly forgotten.

The collections that gained content moved out as their slice landed:
`rootfolder` to `library_reads.py` with slice 2.3's native root folder record,
and `qualitydefinition` and `qualityprofile` to `definitions.py` and
`quality_profiles.py` with slice 2.5. `tag` moved to `tags.py` when Seerr's live
request flow proved that the previously captured read also needs durable
creation.
"""

from __future__ import annotations

import platform
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from .kernel import EMULATED_VERSIONS, SURFACES, Authenticate, answer, api_root, guarded
from .vocabulary import ANSWERED_SURFACES

# What each surface reports about the build it emulates. These are upstream's
# own facts, in the same spirit as `kernel.EMULATED_VERSIONS`: a tool that
# branches on `migrationVersion` or `runtimeName` must see the version of
# upstream whose behaviour we answer with.
EMULATED_BUILD: dict[str, dict[str, object]] = {
    "sonarr": {
        "appName": "Sonarr",
        "instanceName": "Sonarr",
        "version": EMULATED_VERSIONS["sonarr"],
        "buildTime": "2026-06-26T17:21:08Z",
        "branch": "main",
        "migrationVersion": 217,
        "packageVersion": f"{EMULATED_VERSIONS['sonarr']}-ls322",
        "runtimeName": ".NET",
        "runtimeVersion": "6.0.13",
        "packageAuthor": "[linuxserver.io](https://linuxserver.io)",
        "packageUpdateMechanism": "docker",
    },
    "radarr": {
        "appName": "Radarr",
        "instanceName": "Radarr",
        "version": EMULATED_VERSIONS["radarr"],
        "buildTime": "2026-07-12T15:09:31Z",
        "branch": "master",
        "migrationVersion": 242,
        "packageVersion": f"{EMULATED_VERSIONS['radarr']}-ls313",
        "runtimeName": "netcore",
        "runtimeVersion": "8.0.27",
        "packageAuthor": "[linuxserver.io](https://linuxserver.io)",
        "packageUpdateMechanism": "docker",
    },
    "readarr": {
        "appName": "Readarr",
        "instanceName": "Readarr",
        "version": EMULATED_VERSIONS["readarr"],
        "buildTime": "2025-06-10T10:34:36Z",
        "branch": "develop",
        "migrationVersion": 158,
        "packageVersion": f"{EMULATED_VERSIONS['readarr']}-ls157",
        "runtimeName": "netcore",
        "runtimeVersion": "6.0.35",
        "packageAuthor": "[linuxserver.io](https://www.linuxserver.io/)",
        "packageUpdateMechanism": "docker",
    },
}

# Sonarr keeps one deprecated language profile so old clients keep parsing its
# answers; it carries no user data, so the surface reproduces it verbatim.
DEPRECATED_LANGUAGE_PROFILE: list[dict[str, object]] = [
    {
        "name": "Deprecated",
        "upgradeAllowed": True,
        "cutoff": {"id": 1, "name": "English"},
        "languages": [{"language": {"id": 1, "name": "English"}, "allowed": True}],
        "id": 1,
    }
]


def status_payload(surface: str, app_data: Path, started: datetime) -> dict[str, object]:
    """`system/status`, key for key as upstream answers it."""

    system = platform.system()
    return {
        **EMULATED_BUILD[surface],
        "isDebug": False,
        "isProduction": True,
        "isAdmin": False,
        "isUserInteractive": sys.stdin.isatty(),
        # This installation's prefix: upstream's own bin path is not ours to claim.
        "startupPath": sys.prefix,
        "appData": str(app_data),
        "osName": system.lower(),
        "osVersion": platform.release(),
        "isNetCore": True,
        "isLinux": system == "Linux",
        "isOsx": system == "Darwin",
        "isWindows": system == "Windows",
        "isDocker": Path("/.dockerenv").exists(),
        "mode": "console",
        "databaseType": "sqLite",
        "databaseVersion": sqlite3.sqlite_version,
        # Solarr authenticates every request with an API key and has no login
        # form, which is the same shape upstream calls "external".
        "authentication": "external",
        "urlBase": "",
        "startTime": started.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def routes(app_data: Path, started: datetime, authenticate: Authenticate) -> list[Route]:
    """The connection reads: the status everywhere, the rest on the full surfaces."""

    built = [
        _status_route(surface, app_data, started, authenticate) for surface in ANSWERED_SURFACES
    ]
    for surface in SURFACES:
        built.extend(_surface_routes(surface, authenticate))
    return built


def _status_route(
    surface: str, app_data: Path, started: datetime, authenticate: Authenticate
) -> Route:
    async def status(_request: Request) -> Response:
        return answer(surface, status_payload(surface, app_data, started))

    return Route(
        f"{api_root(surface)}/system/status", guarded(authenticate, status), methods=["GET"]
    )


def _surface_routes(surface: str, authenticate: Authenticate) -> list[Route]:
    async def empty(_request: Request) -> Response:
        return answer(surface, [])

    async def language_profiles(_request: Request) -> Response:
        return answer(surface, DEPRECATED_LANGUAGE_PROFILE)

    prefix = api_root(surface)
    # What is left here is what nothing has content for yet. `rootfolder` moved
    # to `library_reads.py` with slice 2.3's root folder record, and
    # `qualitydefinition` and `qualityprofile` moved to `definitions.py` and
    # `quality_profiles.py` with slice 2.5, and `tag` moved to `tags.py` with its
    # first live write — an empty collection registered here would shadow them,
    # because the first matching route answers.
    collections = ("health",)
    built = [
        Route(f"{prefix}/{name}", guarded(authenticate, empty), methods=["GET"])
        for name in collections
    ]
    if surface == "sonarr":
        built.append(
            Route(
                f"{prefix}/languageprofile",
                guarded(authenticate, language_profiles),
                methods=["GET"],
            )
        )
    return built
