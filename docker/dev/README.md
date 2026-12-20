# Local development lab

The development lab runs your checkout's Solarr with real qBittorrent, SABnzbd
and Prowlarr, plus local metadata, indexer and download services. It keeps its
state between sessions. No external provider account is required. Initial image
downloads and application builds require network access.

## Start and use

Prerequisites: Docker with Compose, Python 3.12+, `ffmpeg` and `openssl` on the
host. Run all commands from the **repository root** (`cd ../..` if you are
in `docker/dev/`):

```sh
python tools/dev_env.py up --dev
python tools/dev_env.py status
```

Open **<http://127.0.0.1:13000>** and sign in as **`lab-admin`** /
**`lab-password`**. Use `python tools/dev_env.py up` without `--dev` to run the
built application on port 18989 instead.

`up` creates that administrator when the lab has no accounts yet and prints its
credentials; a lab that already has an account keeps it unchanged.
`python tools/dev_env.py account --role admin|editor|viewer` creates or resets a
lab account. Manage or recover other accounts with `solarr user` and API key
**`lab-key`** (see the [command-line client](../../docs/cli.md#accounts)).

Startup builds Solarr, generates a small playable sample, creates scoped artwork
TLS certificates and configures the services. Subsequent starts preserve manual
configuration and library changes. The lab uses a Compose project unique to the
checkout and stores state in ignored `docker/dev/runtime/`.

| Service | Default URL | Lab credentials |
| --- | --- | --- |
| Solarr — development mode | http://127.0.0.1:13000 | API key `lab-key` |
| Solarr — built application mode | http://127.0.0.1:18989 | API key `lab-key` |
| qBittorrent | http://127.0.0.1:18080 | `admin` / `solarr-tracer` |
| SABnzbd | http://127.0.0.1:18081 | API key `d05a1e2f3c4b5a69788796a5b4c3d2e1` |
| Prowlarr | http://127.0.0.1:19696 | API key `aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa` |

These addresses bind to loopback. The fixture providers supply **Blade Runner
(1982)** and **Show Name** with episodes; the downloaded content is a generated
one-second clip. Search results include deliberately mismatching releases so you
can inspect rejection reasons. Metadata lookup is limited to these sample titles.

Prowlarr connects to local Torznab and Newznab feeds and syncs them through both
Solarr compatibility surfaces. qBittorrent downloads from a local torrent
webseed. SABnzbd fetches real yEnc articles from a local NNTP server. Both clients
and Solarr see downloads and media beneath the same `/data` mount, allowing
hardlink imports. Application databases/configuration have separate mounts.
Fresh qBittorrent configuration disables DHT, peer/local discovery and UPnP;
the local webseed supplies torrent data. Manual settings are preserved on later
starts, so a lab created before these defaults needs a reset or those four
settings disabled in qBittorrent.

## Verify and change code

```sh
python tools/dev_env.py verify
python tools/dev_env.py verify --upgrade
python tools/dev_env.py rebuild
python tools/dev_env.py logs
```

Verification performs acquisitions against the local stack and leaves imported
sample files available to browse. Rebuilding updates the application image while
preserving service state. Unit tests and focused UI checks still provide faster,
more specific feedback during editing; see [development](../../docs/development.md) and
[UI verification](../../docs/ui-verification.md).

`verify --upgrade` temporarily raises the series profile to Bluray, verifies a
torrent upgrade replaces the Web import, then restores its original profile and
Web file. Interrupted runs leave a recovery journal; the next verification uses
it to restore the original state before proceeding.

For source editing, start `python tools/dev_env.py up --dev`. This mounts the
Python sources and adds Vite at <http://127.0.0.1:13000>. Frontend changes reload
through Vite; run `python tools/dev_env.py restart` after Python changes. Dependency
or packaging changes still need `rebuild`. **Use port 13000 in development mode**:
the backend trusts that browser origin for authenticated writes. Port 18989 still
exposes the backend and built assets, but cookie-authenticated writes there are
refused while development mode is active. Plain `up` returns to the built UI.

Vite can write generated routing/cache files in the checkout. Its dependencies,
package store and home directory live under the lab's runtime directory. The
backend source mount is read-only. Use `up --dev` again after stopping the lab
to resume source editing.

## Try failure and recovery

```sh
python tools/dev_env.py scenario stop client
python tools/dev_env.py scenario start client
python tools/dev_env.py scenario stop indexer
python tools/dev_env.py scenario start indexer
python tools/dev_env.py scenario slow
python tools/dev_env.py scenario normal
python tools/dev_env.py scenario bad-login
python tools/dev_env.py scenario restore
python tools/dev_env.py scenario missing-file
python tools/dev_env.py scenario restore
python tools/dev_env.py scenario read-only
python tools/dev_env.py scenario restore
```

`slow` delays local payload transfers; use it before grabbing a new release.
`missing-file` requires an imported file and moves it aside, retaining its library
record so missing-file diagnosis can be exercised. `read-only` removes write
permission from existing library directories. `bad-login` changes the lab
qBittorrent username while retaining its stored password. File/login faults run
one at a time and save recovery information before making changes.

`restore` restores the saved file, directory permissions or username. If a new
file now occupies the missing file's original location, restoration refuses to
overwrite it and keeps the recovery copy. Service outages use `scenario start`;
transfer delays use `scenario normal`.

## Stop or reset

```sh
python tools/dev_env.py down   # preserve all state
python tools/dev_env.py up --dev # resume development mode
python tools/dev_env.py reset # delete only this lab's owned runtime state
python tools/dev_env.py up    # create a fresh lab
```

Reset requires the runtime ownership marker and refuses unsafe/symlinked state.
Use this explicit reset for fresh onboarding or a clean sample library. Existing
qualification stacks keep their own runtime directories and lifecycle.

To test first-time setup yourself, run `reset` followed by `up --empty` (or
`up --dev --empty`). Services start with an unconfigured Solarr, no account
and no sample library. `restart` and `rebuild` preserve that state; a subsequent plain `up`
seeds the default lab. `verify` expects the seeded lab and is not an onboarding
test.

## Coverage limits

The lab exercises real application/client protocols and file operations against
controlled content. It does not establish live provider authentication, public
torrent availability, Usenet retention, rate limits or performance on large media.
Keep real accounts in a separate configuration and media tree when checking those
behaviors. The release qualification runners remain the packaged-release gate.
