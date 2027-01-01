# Install Solarr

Solarr is one process with one SQLite database, serving its API and web UI from
the same address. Docker is the simplest way to run it. After installing, follow
[set up your library](setup.md).

## Docker

You need Docker with Compose, and a checkout of this repository: there is no
published image, so Compose builds one.

```bash
git clone https://github.com/solarr-app/solarr
cd solarr
git checkout "$(git describe --tags --abbrev=0 --match 'v[0-9]*' --exclude 'v*[a-z]*' origin/main)"
```

The last line selects the newest stable [release](https://github.com/solarr-app/solarr/releases);
`main` holds unreleased work. To run a pre-release (`vX.Y.ZbN` or `vX.Y.ZrcN`), check out
that tag directly (or drop `--exclude 'v*[a-z]*'`). Git says you are in a "detached HEAD"
state, which is expected.

### Give Solarr and the download client one shared folder

Do this before the first start. Solarr imports a finished download from the
path the download client reports, so both containers must see it at **the same
path**; there is no remote path mapping. Put downloads and media under one
mount, too: an import is then an instant hardlink that takes no extra space
while the torrent keeps seeding. Across two mounts it is a full copy.

For media and downloads on the host like this:

```text
/srv/data
├── downloads
└── media
    ├── movies
    └── tv
```

create `docker-compose.override.yml` beside `docker-compose.yml`:

```yaml
services:
  solarr:
    volumes:
      - /srv/data:/srv/data
```

Mount the same folder at the same path in qBittorrent or SABnzbd
(`/srv/data:/srv/data`) and have it save to `/srv/data/downloads`. In
Solarr, the root folders are then `/srv/data/media/movies` and
`/srv/data/media/tv`; create those folders first.

The container runs as uid 1000, which must be able to write to the media folders
and read the downloads. Set `user:` in the override for another uid.

### Start it

```bash
docker compose up --build -d
docker compose logs solarr      # shows the setup code
```

Open <http://localhost:3018> and create the administrator with the code from the
line "No administrator yet. Open … with setup code XXXX-XXXX-XXXX". Do it straight
away: until an account exists, anyone with the code can create it. The code
stops working once it does, and a restart issues a new one.

### Compose settings

Set these in the environment or in a `.env` file beside `docker-compose.yml`:

| Variable | Default | Meaning |
| --- | --- | --- |
| `SOLARR_BIND` | `127.0.0.1` | Address the port is published on. `0.0.0.0` makes it reachable from other machines |
| `SOLARR_PORT` | `3018` | Port on the host. Inside the Compose network Solarr listens on 8989 |
| `SOLARR_LIBRARY` | `./library` | Host folder mounted at `/library`, the fallback described [below](#without-docker) |
| `SOLARR_API_KEY`, `SOLARR_ADMIN_USERNAME`, `SOLARR_ADMIN_PASSWORD_FILE` | unset | See [API key and the first administrator](#api-key-and-the-first-administrator) |

The database and `config.toml` live in the `solarr-data` volume at `/data`, and so do
[managed plugins](plugins.md#install-a-plugin), in `/data/plugins`.

If the Docker host cannot create bridge networks, run on the host network, at the
same address:

```bash
docker compose -f docker-compose.yml -f docker-compose.host.yml up --build -d
```

Add `-f docker-compose.override.yml` as well if you made one: Compose only reads
it by itself when no `-f` is given.

A `solarr-data` volume made by an old image that ran as root needs its ownership
handed over once:

```bash
docker compose run --rm --user 0 solarr chown -R 1000:1000 /data /library
```

## Without Docker

You need Python 3.12 or newer, [uv](https://docs.astral.sh/uv/), and Node.js and
pnpm in the versions `package.json` and `.node-version` pin, to build the web UI.
`ffprobe` (part of FFmpeg) is optional: without it Solarr cannot read what is
inside media files or refuse a download that is no real video, and health says so.

```bash
uv sync
uv build --wheel            # also builds the web UI into the checkout
uv run solarr --database solarr.db serve \
  --host 127.0.0.1 --port 3018 --library-root /path/to/library
```

Copy the setup code from the console, open <http://127.0.0.1:3018> and create the
administrator. Pick a port that Sonarr and Radarr do not use (8989 and 7878).

An import goes to the title's own folder, inside the root folder you chose for it.
`--library-root` is only the fallback for a title with no folder recorded.

On bare metal, `solarr serve` applies `umask 077` so the database,
WAL/SHM files and logs are private to the service user. Folders it makes in the
library take the umask it was started with instead, so a media server running as
another user can read them; set `SOLARR_LIBRARY_UMASK` (octal, such as `022`) to
choose one.

### Managed plugins

`solarr plugin add` installs plugins into the folder `SOLARR_PLUGINS_DIR` names, and
the server loads them from there. Set it once, to the same absolute path, for both the
server and the commands, in a folder Solarr's user can write to; without it managed
plugins are off and the commands say so, and a relative path is refused. Run the
commands as the user Solarr runs as: what they install is readable only by the user that
ran them, so the server could not load plugins another user installed. The commands
also need `git` and uv on `PATH`:

```bash
export SOLARR_PLUGINS_DIR=/var/lib/solarr/plugins
uv run solarr plugin add https://github.com/ORG/REPO
```

## A private package index

A plugin's dependencies come from the package index uv is configured with, PyPI by
default. uv does not read pip's settings, so configure the index for uv, for the user
that runs the commands: in its `uv.toml` (`~/.config/uv/uv.toml`, which is
`/data/.config/uv/uv.toml` in the image)

```toml
[[index]]
url = "https://pypi.example.com/simple"
default = true
```

or with the `UV_DEFAULT_INDEX` environment variable. In Docker, set that under
`environment:` in `docker-compose.override.yml`; `docker compose exec` passes it on to
the command. A `user:` override for a uid the image does not know makes the home folder
`/`, so `/data/.config/uv/uv.toml` is not read; use `UV_DEFAULT_INDEX` then, or set
`UV_CONFIG_FILE: /data/.config/uv/uv.toml` the same way.

## API key and the first administrator

On first start the host generates a random API key (32 hex characters) and
writes it to `config.toml` beside the database, readable only by its owner
(mode 0600). It is never printed to the log. Settings → General shows it to
administrators and regenerates it; a regenerated key replaces the old one on
every surface at once, including open SignalR connections, so update each
connected app.

These environment variables cover automated deployments:

- `SOLARR_API_KEY` sets the key instead of the file. It wins over
  `config.toml`, is never written to it, and Settings shows it as set by the
  environment, regenerable only by changing the variable and restarting.
- `SOLARR_ADMIN_USERNAME` with `SOLARR_ADMIN_PASSWORD_FILE` (recommended, for
  example a Docker secret) or `SOLARR_ADMIN_PASSWORD` creates the first
  administrator at `serve` startup when the host has no account yet. Once any
  account exists they are ignored with an info log line, so changing them
  later changes nothing. Both a username and exactly one password form are
  required, or `serve` refuses to start. The file form keeps the password out
  of the process environment; `SOLARR_ADMIN_PASSWORD` is removed from it once
  read.

```bash
SOLARR_ADMIN_USERNAME=admin SOLARR_ADMIN_PASSWORD_FILE=/run/secrets/solarr_admin \
  uv run solarr --database solarr.db serve --host 0.0.0.0 --port 3018
```

A host without an administrator otherwise logs a one-time setup code at each
start, kept in memory only; the web UI's *Create administrator* page asks for
it. Wrong codes count against the sign-in throttle for the caller's address.
An API-key caller can create the first administrator without a code.

The same first account can be created offline, with the host stopped:
`uv run solarr --database solarr.db user create admin --role admin` (prompts,
or `--password-stdin` / `--password-file PATH`).

## Behind a reverse proxy

If a reverse proxy changes the host or scheme seen by Solarr, set
`SOLARR_PUBLIC_ORIGIN` to the browser-facing origin, for example
`https://media.example.com` (no path or trailing slash). Browser-session writes
must match this exact origin; without this setting they must match the request
URL seen by the host. Use `--root-path /account/solarr` separately for the
proxy's URL prefix. HTTPS public origins also use Secure session cookies, so
set an `https://` origin whenever the proxy terminates TLS.

Sign-in throttling counts failures per client address (per /64 for IPv6). When the proxy runs on
another host (or container), trust it so Solarr sees real client addresses
through `X-Forwarded-For`; otherwise every client shares the proxy's address and
one person's failed sign-ins throttle everyone. Solarr logs a warning when
proxy headers arrive from a proxy it does not trust:

```bash
uv run solarr --database solarr.db serve --forwarded-allow-ips 172.18.0.2
```

The option defaults to uvicorn's `FORWARDED_ALLOW_IPS` environment variable, or
`127.0.0.1`. In Docker, set that variable, and `SOLARR_PUBLIC_ORIGIN`, under
`environment:` in `docker-compose.override.yml`. If the proxy blocks live updates, the
UI falls back to polling; [live updates through a proxy](proxy-streaming.md) has
an nginx configuration that lets them through.

Compatibility clients (`*arr` APIs and SignalR) may authenticate with
`?apikey=` or `?access_token=` in the query string. Solarr redacts those values
from its own logs, but reverse proxies record raw request URIs in access logs by
default. Prefer the `X-Api-Key` header where clients support it, keep
compatibility clients on the internal network bypassing the public proxy, or
configure the proxy to omit query strings and restrict access-log permissions.

## Upgrade

1. [Back up](backup-restore.md) the database, `config.toml` and the plugin folder's
   `plugins.json`. Migrations only run forwards, so the backup is the only way back to
   the older version.
2. Read the [changelog](../CHANGELOG.md) for breaking changes.
3. Move the checkout to the newest stable release (or a specific pre-release tag such as
   `vX.Y.Zb1`), build it, check your plugins against it and switch over:

   ```bash
   git fetch --tags origin
   git checkout "$(git describe --tags --abbrev=0 --match 'v[0-9]*' --exclude 'v*[a-z]*' origin/main)"
   docker compose build
   docker compose run --rm solarr solarr plugin check   # the new version; the old one still runs
   docker compose up -d
   ```

`plugin check` is optional, and only matters if you added plugins with
`solarr plugin add`. It loads each one the way the new version will, while the old
version keeps running. A plugin that must be rebuilt for the new version's Python is
built now, in a folder of its own beside the existing one, so the new version starts
with it ready; the list of plugins and what the running Solarr uses stay as they were.
It exits non-zero and names each plugin the new version would not load, with the
reason. You can then stay on the old version, or switch and fix that plugin, for
example with `solarr plugin update NAME`. Without `check`, the new version rebuilds
what it needs as it starts, within two minutes in all; a plugin that is not ready by
then is named by the *Plugins* health check with the command to run, and its
connections keep their settings.

Without Docker the checkout is updated in place, so stop Solarr first. With
`SOLARR_PLUGINS_DIR` set as for the server ([managed plugins](#managed-plugins)):

```bash
# stop Solarr, then:
git fetch --tags origin
git checkout "$(git describe --tags --abbrev=0 --match 'v[0-9]*' --exclude 'v*[a-z]*' origin/main)"
uv sync
uv build --wheel            # rebuilds the web UI into the checkout
uv run solarr plugin check
# start Solarr
```

`uv sync` leaves managed plugins alone: they live in their own folders, not in the
checkout's environment.

Solarr migrates its database as it starts. To hear about releases, choose *Watch* →
*Custom* → *Releases* on the [repository](https://github.com/solarr-app/solarr).
