# Solarr

Solarr manages your movies and TV in one application. It does what Sonarr and
Radarr do together: it watches for the titles you want, sends releases to your
download client, then imports, renames and upgrades the files.

- **One of everything.** One process, database, library, calendar, queue and web UI
  for movies and series, on desktop and phone.
- **Works with your existing tools.** Sonarr- and Radarr-compatible APIs let
  Prowlarr, Overseerr, Bazarr and Recyclarr connect without changes.
- **Brings your library with you.** It imports Sonarr and Radarr databases
  without writing to them.
- **Plugins, not forks.** Indexers, download clients, metadata providers, notifiers
  and media servers are Python packages with one small contract. `solarr plugin add`
  installs one, with its own dependencies, on the data volume.

**Status:** pre-1.0.
Expect changes between minor versions; the [changelog](CHANGELOG.md) lists the
breaking ones. Read the [known limitations](#known-limitations) before you switch.

## Screenshots

<p>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/library-dark.webp">
  <img src="docs/images/readme/library-light.webp" width="76%" alt="The library: movie and series posters side by side">
</picture>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/phone-dark.webp">
  <img src="docs/images/readme/phone-light.webp" width="22%" alt="The library on a phone">
</picture>
</p>
<p>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/title-dark.webp">
  <img src="docs/images/readme/title-light.webp" width="49%" alt="A series page: its seasons, episodes and the quality of each file">
</picture>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/calendar-dark.webp">
  <img src="docs/images/readme/calendar-light.webp" width="49%" alt="The calendar: a month of episodes, coloured by whether the file is on disk">
</picture>
</p>

## Quick start

```bash
git clone https://github.com/solarr-app/solarr
cd solarr
git checkout "$(git describe --tags --abbrev=0 --match 'v[0-9]*' --exclude 'v*[a-z]*' origin/main)"   # the newest stable release
docker compose up --build -d
docker compose logs solarr      # shows the setup code
```

Open <http://localhost:3018> and create the administrator with that code.

This is enough to look around. Before you download anything, Solarr and your download
client need [one shared folder](docs/installation.md#give-solarr-and-the-download-client-one-shared-folder),
or imports will fail.

## Documentation

| I want to | Read |
| --- | --- |
| Install, configure or upgrade Solarr | [Install Solarr](docs/installation.md) |
| Get from an empty library to automatic downloads | [Set up your library](docs/setup.md) |
| Move from Sonarr or Radarr | [Move from Sonarr or Radarr](docs/setup.md#move-from-sonarr-or-radarr) |
| Connect Prowlarr, Overseerr, Bazarr or Recyclarr | [Connect other applications](docs/connecting-apps.md) |
| Find out why something does not work | [Troubleshooting](docs/setup.md#troubleshooting) |
| Back up or restore | [Back up and restore](docs/backup-restore.md) |
| Use the command line | [Command-line client](docs/cli.md) |
| Install a plugin | [Install a plugin](docs/plugins.md#install-a-plugin) |
| Write a plugin | [Write a plugin](docs/plugins.md#write-a-plugin) |
| Contribute | [Contributing](CONTRIBUTING.md) |

[All documentation](docs/README.md)

## Known limitations

- **Large libraries:** verified up to about 10,000 titles. At that size the
  first list view after a change, and the compatibility list endpoints Prowlarr
  and request tools call, take seconds rather than milliseconds.
- **Browsers:** desktop and phone layouts are verified in Chromium and WebKit
  (Safari) engines. Firefox has not yet passed the full failure-path
  qualification.
- **Live updates** through some reverse proxies fall back to polling
  ([operation without live updates](docs/proxy-streaming.md)).
- **Seeding cleanup:** an upgrade leaves the replaced release's torrent and
  data in the client. *Unused downloads* under Activity lists and removes what
  no library file uses, and an opt-in *Completed downloads* setting removes
  each imported download once its client has finished seeding it. Neither has
  had long use against real clients yet.
- **Anime:** absolute, ordinal season and TheXEM per-episode scene numbering
  work for TVDB-numbered series, but only TheTVDB supplies absolute numbers, so
  anime needs a TheTVDB source, which new hosts start with. A title whose
  releases use another season number is entered by hand or imported from
  Sonarr, not read from TheXEM. Full AniDB metadata is not implemented yet.
- **Naming:** a format with a token Solarr does not know is refused rather
  than saved, including when a tool such as Recyclarr pushes it.
- **Files** are organized by moving within one filesystem only.
- **Indexers** have no priority setting; all rank equally.
- **Notifiarr** is untested with a real account.

Solarr is distributed only as source from this repository. A package or image
published elsewhere under its name does not come from this project.

## How Solarr is built

Solarr is developed mostly through agentic software development: AI coding
agents write most of the code, tests and documentation, directed and reviewed
by a human maintainer who decides what gets built and accepts each change.
The project leans on guardrails that hold whoever writes the code: strict
static typing, thousands of automated tests including a parser corpus drawn
from upstream test suites, recorded compatibility captures, independent review
of behaviour changes, browser verification of UI changes, and decision records
for every consequential design choice.

## Development

`python tools/dev_env.py up` starts a local Solarr with real qBittorrent, SABnzbd and
Prowlarr and sample media; [local development](docker/dev/README.md) has its
addresses and sign-in. [CONTRIBUTING.md](CONTRIBUTING.md) covers setup and checks, and
open work is in the [issues](https://github.com/solarr-app/solarr/issues).

## Metadata credits

This product uses TMDB and the TMDB APIs but is not endorsed, certified, or
otherwise approved by [TMDB](https://www.themoviedb.org). Metadata provided by
[TheTVDB](https://thetvdb.com); please consider adding missing information or
subscribing. TV information provided by [TVmaze](https://www.tvmaze.com),
licensed under CC BY-SA. Scene episode numbering provided by
[TheXEM](https://thexem.info).

Solarr ships shared TMDB and TheTVDB access, so movies, series and anime work
without a key; your own credential replaces it. TMDB's license excludes commercial
use, so selling or hosting Solarr commercially needs your own agreement with TMDB,
and the shared token in `src/solarr/builtins/_tmdb_shared.py` emptied or replaced
with yours. Do the same with the TheTVDB key in
`src/solarr/builtins/_tvdb_shared.py`. Solarr runs no metadata proxy. TVmaze covers
TV without a key.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
