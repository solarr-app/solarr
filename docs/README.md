# Solarr documentation

## Using Solarr

- [Install Solarr](installation.md): Docker, plain Python, reverse proxies, upgrades
- [Set up your library](setup.md): sources, download clients, moving from Sonarr or
  Radarr, troubleshooting
- [Connect other applications](connecting-apps.md): Prowlarr, Overseerr, Bazarr, Recyclarr
- [Command-line client](cli.md)
- [Back up and restore](backup-restore.md)
- [Live updates through a proxy](proxy-streaming.md)

## Extending Solarr

- [Install and write plugins](plugins.md)
- [Python client for the API](../packages/sdk-python/README.md)
- [Release-name parser](../packages/parser/README.md), usable on its own, and how it
  [differs from Sonarr and Radarr](divergences.md)

## Working on Solarr

- [Contributing](../CONTRIBUTING.md), then the [development workflow](development.md)
- [Product direction](../PLAN.md)
- [Architecture](architecture.md), [state machines](state-machines.md) and
  [domain language](../CONTEXT.md)
- [Decision records](adr/README.md): why things are the way they are
- [Design system](../DESIGN.md), [frontend guide](../frontend/README.md) and
  [UI verification](ui-verification.md)
- [Local development lab](../docker/dev/README.md) and [benchmarks](../benchmarks/README.md)
- [Releasing](releasing.md)

## Recorded traffic

Requests captured from real applications. The compatibility code and its tests cite them.

- [Prowlarr](prowlarr-sync-capture.md)
- [Overseerr, Bazarr, Recyclarr and Notifiarr](compat-scope-capture.md)
