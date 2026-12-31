"""Preseed each application's ``config.xml`` for the capture stack.

The linuxserver images generate a random API key on first start, which the
host-side driver cannot know in advance. Writing the file first pins the key,
the port, and the instance name so the capture run is reproducible, and keeps
authentication on the API-key path Prowlarr actually uses.
"""

from __future__ import annotations

import os
import sys

APPS = {
    "prowlarr": (9696, "Prowlarr"),
    "sonarr": (8989, "Sonarr"),
    "radarr": (7878, "Radarr"),
    "readarr": (8787, "Readarr"),
}


def config_xml(port: int, instance: str, api_key: str) -> str:
    return (
        "<Config>\n"
        "  <BindAddress>*</BindAddress>\n"
        f"  <Port>{port}</Port>\n"
        f"  <SslPort>{port + 1000}</SslPort>\n"
        "  <EnableSsl>False</EnableSsl>\n"
        "  <LaunchBrowser>False</LaunchBrowser>\n"
        f"  <ApiKey>{api_key}</ApiKey>\n"
        "  <AuthenticationMethod>External</AuthenticationMethod>\n"
        "  <AuthenticationRequired>DisabledForLocalAddresses</AuthenticationRequired>\n"
        "  <Branch>master</Branch>\n"
        "  <LogLevel>debug</LogLevel>\n"
        "  <UrlBase></UrlBase>\n"
        f"  <InstanceName>{instance}</InstanceName>\n"
        "  <UpdateMechanism>Docker</UpdateMechanism>\n"
        "  <AnalyticsEnabled>False</AnalyticsEnabled>\n"
        "</Config>\n"
    )


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: arr_conf.py RUNTIME_DIR [APP ...]", file=sys.stderr)
        return 2
    runtime = sys.argv[1]
    wanted = sys.argv[2:] or list(APPS)
    unknown = [app for app in wanted if app not in APPS]
    if unknown:
        print(f"unknown app(s): {', '.join(unknown)}", file=sys.stderr)
        return 2
    for app in wanted:
        port, instance = APPS[app]
        api_key = os.environ.get(f"{app.upper()}_API_KEY", f"{app}0000000000000000000000000000")
        directory = os.path.join(runtime, app)
        os.makedirs(directory, exist_ok=True)
        with open(os.path.join(directory, "config.xml"), "w", encoding="utf-8") as handle:
            _ = handle.write(config_xml(port, instance, api_key))
    print(f"seeded {', '.join(wanted)} config under {runtime}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
