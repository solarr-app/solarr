# Command-line client

Stateful CLI commands normally target a running host. An explicit `--server`
takes precedence over `SOLARR_URL`; the API key always comes from
`SOLARR_API_KEY`, set to the host's key from Settings → General. There is
deliberately no default URL, and the CLI never reads a host's `config.toml`
on its own: a server command addresses a URL, which may be another machine.
On the host itself, the key is the `api_key` line of that file.

```bash
SOLARR_API_KEY=<key> \
  uv run solarr --server http://127.0.0.1:3018 movie list

SOLARR_URL=http://127.0.0.1:3018 SOLARR_API_KEY=<key> \
  uv run solarr series show show-name
```

Supplying `--database` explicitly selects offline direct-database operation and
takes precedence over `SOLARR_URL`. It is mutually exclusive with `--server`,
migrates the database before using it, and refuses to run while a host owns the
database. Authentication or network failure never falls back to SQLite. The pure
`solarr parse` command remains local and needs neither server nor database.
A failure prints `error: …` on standard error and exits 1; a usage mistake exits 2.

## Output

Results go to standard output, as text for reading when that is a terminal and as one
line of JSON when it is a pipe, a file or a command substitution. `--output json` or
`--output text` (short `-o`) chooses for any command, before or after its words:

```bash
uv run solarr queue                      # a table on a terminal
uv run solarr queue | jq '.items[].id'   # JSON, because it is piped
uv run solarr queue -o json              # JSON on a terminal
uv run solarr queue -o text | less -S
```

Use JSON in scripts: it is the host's answer unchanged and the only stable format. The
text layout may change in any release. A table leaves out fields with structure of their
own and names them below it; a command's `show`, or JSON, has them. Errors and exit codes
are the same in both. `diagnostics log-file` prints the file as it is in either.
`acquisition watch` prints one JSON line for each state; as text, one line for each
state and then the settled entry.

| Area | Commands | Runs against |
| --- | --- | --- |
| Host | `serve` | `--database` only; it is the host |
| Library | `movie`, `series`, `root-folder` | host or `--database` |
| Library | `metadata`, `library`, `removal`, `media-kind`, `tag`, `item-file`, `manual-import`, `file-organization`, `cleanup` | host only |
| Library | `catalog` (episode catalog repair) | `--database` only, host stopped |
| Acquisition | `acquisition`, `upgrade`, `cutoff-unmet`, `release`, `search`, `queue`, `blocklist`, `download-transfer`, `wanted`, `wanted-titles`, `history`, `calendar`, `overview` | host only |
| Diagnostics | `health`, `status`, `updates`, `logs`, `diagnostics`, `indexer-status` | host only |
| Configuration | `quality-profile`, `custom-format` (`test`, `translate`, `import` and `export` are host only) | host or `--database` |
| Configuration | `indexer`, `download-client`, `metadata-provider`, `notifier`, `media-server`, `plugin` (the list), `quality-size`, `naming`, `settings` | host only |
| Configuration | `plugin add`, `installed`, `update`, `rollback`, `remove`, `check` ([managed plugins](#managed-plugins)) | local, where Solarr runs; neither accepted |
| Configuration | `user` | host or `--database` |
| Configuration | `request` | host only |
| Migration | `import` | `--database` only, host stopped |
| Parsing | `resolve`, `resolve-path` | host or `--database` |
| Parsing | `parse` | local, neither needed |

Use `uv run solarr <command> --help` for each command's options. The examples
below assume `SOLARR_URL` and `SOLARR_API_KEY` point at a host; the table shows
where `--database` works instead.

`uv run solarr` is how a checkout reaches the CLI. An installed wheel puts `solarr`
on `PATH`, and a container has it too, where the host listens on port 8989:

```bash
docker compose exec -e SOLARR_URL=http://127.0.0.1:8989 solarr solarr status
```

That uses the `SOLARR_API_KEY` given to compose. A generated key is not in the
container's environment: in `docker compose exec solarr sh`, run
`read -r SOLARR_API_KEY; export SOLARR_API_KEY` and paste it from Settings > General,
which also keeps it off the host's process list.

## Library records

```bash
uv run solarr movie add blade-runner \
  --title "Blade Runner" --year 1982 --tmdb-id 78 \
  --edition "directors-cut=Director's Cut"

uv run solarr series add show-name \
  --title "Show Name" --episode S01E01 --episode S01E02
```

Each target has an explicit key. A series is a complete claim-ready record, so
at least one canonical episode is required. `update` accepts the same complete
aggregate as `add`; `remove` deletes the target and its child records
transactionally.

## Adding and editing titles

`library` works with any media kind on a running host, using what its metadata
providers know rather than a record you write yourself:

```bash
uv run solarr metadata search "blade runner"       # prints kind, namespace and id
uv run solarr library resolve --media-kind movie --namespace tmdb --value 78 -o json
uv run solarr library add --media-kind movie --namespace tmdb --id 78 \
  --root-folder /media/movies --profile hd          # prints its target; repeating is safe
uv run solarr library list --missing-only --sort title
uv run solarr library show TARGET                   # its items, with their keys

uv run solarr library monitoring TARGET --unmonitor-item ITEM
uv run solarr library bulk-edit --target TARGET --target OTHER --profile hd
uv run solarr library list --numbering-suggested    # series whose metadata suggests otherwise
uv run solarr library numbering TARGET anime        # or standard, daily; renames no file
uv run solarr tag add keep                          # prints the tag's id
uv run solarr library set-tags TARGET 1
uv run solarr library remove TARGET                 # files stay without --delete-files
```

`TARGET` is the `target` that `library add` and `library list` print, as `OWNER/KEY`.
`bulk-edit` and `bulk-remove` try every title, print each outcome and exit 1 naming any
they did not reach.

`library remove` and `bulk-remove` wait for the last file, which can take longer than the
command does for a long series. `removal start` answers at once and the host works on:

```bash
uv run solarr removal start TARGET OTHER --delete-files   # prints its id
uv run solarr removal show ID                             # state, and each title's outcome
uv run solarr removal list                                # running and recent ones
```

`removal show` exits 1 naming any title that could not be removed. A host restart ends a
running removal and forgets it; start it again for the titles still in the library. A title
whose files were partly deleted by then is unmonitored, so they are not downloaded again.

`item-file forget TARGET/ITEM` makes one item missing again, so a search can replace a
broken file. The file stays on disk unless you add `--delete-file`:

```bash
uv run solarr item-file list --target TARGET        # each item and its file's path
uv run solarr item-file forget TARGET/ITEM --delete-file
```

It exits 1 if the file could not be deleted, and then the file stays tracked.

Size limits are stored from JSON, so a whole change is accepted or refused at once:

```bash
uv run solarr quality-size list > sizes.json
# keep only the rows to change, and edit minimum, maximum and preferred
uv run solarr quality-size set --file sizes.json
uv run solarr quality-size reset movie bluray-1080p   # or reset-all
```

A stored row stops following upstream's default until it is reset, even if its values
are unchanged, which is why the file should name only the rows you are changing.

## Searching and grabbing

`release search` lists what the automatic search would consider, judged, and
grabs nothing. Each row carries an opaque server-held `id` (never the raw
download URL). `release grab` takes that `id` back; pass `--category` to
override the download client's category:

```bash
uv run solarr series show show-name | jq -r '.episodes[].key'   # the item keys

CANDIDATE=$(uv run solarr release search --target tv/show-name --item KEY1 --item KEY2 \
  | jq -r '[.[] | select(.accepted and .grabbable)][0].id')
uv run solarr release grab "$CANDIDATE"
```

`accepted` is the profile's verdict and `grabbable` says the release claims these
items. Grabbing a row that is grabbable but not accepted overrules the profile or
the blocklist, and the queue entry says so. A grab that could not start still
prints its queue entry, then exits 1 with the reason. `search start --target OWNER/KEY --item KEY` runs the automatic search in the
background and prints its operation, which `search show ID` and `search cancel ID`
follow. Starting the same search again joins it; a conflicting one is refused with
the `search_busy` operations it waits on. `custom-format test RELEASE
[--profile KEY] [--size BYTES]` explains a release name against the stored formats
and stores nothing.

## Diagnosing and recovering

```bash
uv run solarr status                          # version, data directory, disk space
uv run solarr updates                         # newer releases; -o json holds their notes
uv run solarr health                          # the latest result of every check
uv run solarr logs --level warning
uv run solarr queue --state grabbed --state failed --current
uv run solarr acquisition download ID --details   # the live transfer, changing nothing
uv run solarr acquisition retry ID
uv run solarr blocklist add ID --reason "bad audio" --remove --search
uv run solarr acquisition remove ID               # clear an entry without blocking it
```

`blocklist add` changes only the blocklist unless `--remove` (with `--delete-data`
if the download should go too) or `--search` asks for more. It exits 1 if any step
failed, and the output says which. Repeating it with those options would act again, so
check the queue before retrying one whose answer was lost. `blocklist unblock ID...` and
`blocklist remove ID` forget entries, and `acquisition reconcile` reports duplicate
legacy transfers, changing them only with `--apply`.

`--delete-data` also reaches an imported entry's finished download, so a replaced or
blocked release can leave the client. It is left, and `detached` says why, while another
entry is still downloading it or one of its files is a library file. Downloads that no
library file uses can be found and removed from the shell. A client needs a category set
for this, so Solarr only lists its own downloads:

```bash
uv run solarr download-transfer unused                     # each with its CLIENT:HANDLE
uv run solarr download-transfer remove qbit:HASH qbit:HASH   # with their data; exits 1 if any was left
uv run solarr settings set-completed-downloads --remove     # remove imports once done seeding
```

`upgrade` exits 1 naming any entry that did not start. A large sweep can outlast its
300-second wait and carries on regardless, so give it a longer `--wait` or read
`acquisition list`. `acquisition watch ID` follows an entry until it is imported or
failed, printing a line for each state and exiting 1 if it failed. It keeps trying
through a host restart, so give a script `--timeout`:

```bash
uv run solarr overview                       # counts, and what needs a person
uv run solarr wanted --missing-only          # every item, named and explained
uv run solarr history --target TARGET --state failed
uv run solarr calendar --start 2026-11-01 --end 2026-11-30
uv run solarr indexer-status                 # indexers in failure back-off
uv run solarr search list --target TARGET    # its searches, active and recent
uv run solarr acquisition watch ID --timeout 3600
uv run solarr diagnostics run-health         # then read health
uv run solarr diagnostics set-logging debug
uv run solarr diagnostics log-file solarr.txt | grep Error   # plain text, not JSON
```

## Importing, naming and organizing files

A manual import reads a folder on the host and asks a person what each file is:

```bash
uv run solarr manual-import scan /downloads/done   # each file and its candidates
# write the choices to selection.json:
# {"folder": "/downloads/done",
#  "files": [{"path": "A.mkv", "target": "TARGET", "item_keys": ["ITEM"]}]}
uv run solarr manual-import preview --file selection.json   # writes nothing
uv run solarr manual-import run --file selection.json
```

`run` imports each file on its own and exits 1 naming any that failed; repeating it
is safe. Saved names apply to later imports and proposals, and nothing moves until a
proposal is applied:

```bash
uv run solarr naming show                          # each owner's fields
uv run solarr naming preview movie --value 'movie_file={Movie Title} {Release Year}'
uv run solarr naming set movie --value 'movie_file={Movie Title} {Release Year}'

uv run solarr file-organization preview TARGET     # prints the proposal and its entries
uv run solarr file-organization apply ID --entry ENTRY
uv run solarr file-organization show ID            # it moves in the background
```

`cleanup` asks a media server what nobody has played, and deletes nothing:

```bash
uv run solarr cleanup start --instance jellyfin --age-days 60   # prints the scan
uv run solarr cleanup show SCAN
uv run solarr cleanup candidates SCAN --preset movies
uv run solarr cleanup exclude TARGET                # or include
```

## Indexers, download clients and other plugins

`indexer`, `download-client`, `metadata-provider`, `notifier` and `media-server` work
alike. `plugin --kind KIND` lists what is installed and the configuration each takes.
A credential goes in `--config-file`, a file or `-` for standard input, because the
process list and shell history keep anything given to `--set`:

```bash
uv run solarr plugin --kind notifier
uv run solarr notifier add web --plugin org.solarr.webhook --config-file web.json
uv run solarr notifier test web --plugin org.solarr.webhook --config-file web.json
uv run solarr notifier update web --plugin org.solarr.webhook --name Web \
  --config-file web-without-secret.json --keep-secret secret
uv run solarr notifier list
```

`show` and `list` print a secret as `********`. `update` states the configuration
whole, so `--keep-secret FIELD` leaves a stored secret alone, which the host allows
only while its destination stays the same. The name, whether it runs, and an
indexer's tags or a notifier's events stay as they are unless stated. `test` exits 1
if the service did not answer properly, and only `--keep-secret` ties it to the saved
instance, so only then does an indexer's result count towards that instance's
back-off. `--event` or `--no-events` chooses a notifier's events, and `--tag-id` or
`--no-tags` an indexer's tags.

## Quality profiles and custom formats

```bash
uv run solarr quality-profile definitions   # the qualities a profile can rank
uv run solarr quality-profile add web --name Web \
  --group webdl-720p,webrip-720p --group webdl-1080p --cutoff webdl-1080p \
  --score hevc=120 --min-score 50
uv run solarr quality-profile assign web --target TARGET

uv run solarr custom-format add hevc --name HEVC \
  --specification release-title,pattern=x265,required
```

`custom-format add --help` lists every specification's kind and keys. Formats also
travel as upstream's documents, read against the application that wrote them:

```bash
uv run solarr custom-format translate radarr --file formats.json   # stores nothing
uv run solarr custom-format import radarr --file formats.json
uv run solarr custom-format export radarr --key hevc
```

`import` exits 1 naming any document it refused, and `--replace` overwrites a stored
format of the same name. A format that lost a condition is stored switched off, and
the output says what it lost.

## Settings

`settings rss-sync`, `search-sweep`, `stalled-downloads`, `completed-downloads`,
`unmonitor-deleted`, `scene-numbering`, `extra-files`, `season-packs`, `update-check` and `media-analysis` each read a document, and `settings set-NAME` saves it whole:

```bash
uv run solarr settings set-rss-sync --enabled --interval-minutes 30
uv run solarr settings set-search-sweep --no-enabled --interval-hours 12 --budget 7
uv run solarr settings set-season-packs --upgrade threshold --threshold 60
```

The API key has no command: a shell using the CLI already holds it, and regenerating
it would replace the key that shell runs with. Both are in Settings → General.

## Accounts

The web UI signs in with a username and password. Accounts can also be
managed, and a locked-out host recovered, from the shell: with the API key
against a running host, or with `--database` while the host is stopped:

```bash
SOLARR_URL=http://127.0.0.1:3018 SOLARR_API_KEY=<key> \
  uv run solarr user add alice --role admin   # prompts for the password

uv run solarr --database solarr.db user create admin --role admin \
  --password-file /run/secrets/solarr_admin
```

`create` is another name for `add`. `solarr user list`, `set-password NAME`,
`set-role NAME ROLE` and `remove NAME` complete the set. Roles are `admin`
(everything), `editor` (library changes, searches, imports), `viewer`
(read-only) and `requester` (asks for titles and sees nothing else of the library). `--password-stdin` reads the password from standard input and
`--password-file PATH` from a file (one trailing line break is dropped)
instead of prompting; a password is never a command-line argument.

With a connected media server that supports sign-in (such as Jellyfin), new
users can sign in automatically as requesters once requests are enabled.
Control that setting or import and link accounts directly:

```bash
solarr user external-sign-in              # show whether first-sign-in creation is on
solarr user external-sign-in off          # require explicit import or link
solarr user import-list [--server KEY]    # list people and their status
solarr user import ID... [--server KEY] [--role requester|viewer|editor]
solarr user link NAME ID [--server KEY]   # link a non-admin local account
solarr user unlink NAME --password-stdin  # detach back to a local password
```

`import-list`, `import` and `link` require a running host (`--server`);
`external-sign-in` and `unlink` also work offline with `--database`.
`--server` is optional when exactly one auth-capable media server is enabled.

### Requests

**Household requests** start switched off (`solarr request enable` / `solarr request disable`).
Switching it off gates Requester accounts, automatic external Requester sign-in, and weekly limits
without locking operators out of **Discover** (`/discover`) or **Default add destinations**
(`solarr request defaults`).
What a requester may ask for is given as `KIND=LIMIT`: `KIND` is `movie`,
`series` or `audiobook`, `LIMIT` how many a week, `unlimited` or `off`. A kind
left out gets its default when the account is added, and keeps its allowance
when it is changed. `off` keeps the limit for when the kind is allowed again.

```bash
solarr request enable                     # turn household requests on (disable turns them off)
solarr request default-limits movie=10 series=unlimited audiobook=off
solarr user add sam --role requester --request movie=2 --request series=off
solarr user set-requests sam series=4
solarr user set-requests sam --reset-kind movie
solarr user set-requests sam --use-defaults
solarr user bulk-requests --user sam --user kim movie=4
solarr user bulk-requests --user sam --user kim --use-defaults
solarr request list                       # who asked for what, and its status
solarr request defaults                   # folder, profile and default limits per media kind
solarr request defaults movie --root-folder /media/movies --profile hd
```

Nobody can request a media kind until both its defaults are set. Titles are
asked for in the web UI on **Discover** (`/discover`) and tracked on
`/requests`; the API key cannot submit requests.

## Managed plugins

`plugin add`, `plugin installed`, `plugin update`, `plugin rollback`, `plugin remove` and `plugin check`
install plugin code into its own folder under `SOLARR_PLUGINS_DIR`. They run where Solarr runs, on that folder, and
refuse `--server`, `--database` and `--kind`; no API route installs code. Restart Solarr after
a change.

```bash
uv run solarr plugin add https://github.com/ORG/REPO            # newest release tag
uv run solarr plugin add https://github.com/ORG/REPO@v1.2.0     # a tag, branch or commit
uv run solarr plugin add https://github.com/ORG/REPO#subdirectory=PATH
uv run solarr plugin add /absolute/path/to/folder
uv run solarr plugin installed
uv run solarr plugin update NAME          # one plugin; without NAME, every plugin
uv run solarr plugin update --dry-run     # only report what would change
uv run solarr plugin rollback NAME        # back to the version before the last update
uv run solarr plugin remove NAME
uv run solarr plugin check                # would this version of Solarr load each plugin?
```

`add` states the version (the tag, or "unreleased") and the commit, then asks before
it builds anything; `--yes` answers for you and is required without a terminal. A
plugin can read and change everything Solarr can, so install only code you trust.
Adding the same source again is refused and points at `update`; adding an installed
plugin from another source, or with another `@REF`, replaces it with the same checks as
`update`. `installed` lists each plugin with the plugin IDs it provides, `path`, the
folder put on its import path, and `previous`, the version before the last update, and
says what is wrong when that folder is missing.

`update` moves a plugin to the newest release tag, or to the newest commit of the branch
it follows when its repository has no release tags. A plugin from a folder is updated
whenever the folder's contents changed, also without a new version number. A plugin
added with `@REF` is pinned and reported as `"pinned"`; one with nothing newer as
`"unchanged"`, and an updated one as `"updated"`. When a plugin's folder is missing, `update` rebuilds the
recorded version without asking, also for a pinned plugin, and reports `"rebuilt"`
(`"rebuild"` with `--dry-run`). A plugin from a folder whose contents changed since is
updated to them instead, and one holding compiled packages is rebuilt only on the Python
it was installed for. An update states the versions and asks first, as `add` does; `--yes` answers
for you, and `--dry-run` only reports the version available. The install it replaces
is kept as the previous one.

Before it records the new version, `update` compares the plugin's definitions and
refuses one that would stop saved connections working: a plugin ID no longer provided or
now of another kind, a raised settings version without a conversion, a lowered settings
version (use `rollback`), or, at the same settings version, a setting removed, a new
required setting, a setting made required, or a secret setting made non-secret. It names each reason; `--force` installs
it anyway. Updating every plugin carries on past one that fails, reports it as
`"failed"` with the reason and exits 1. A running Solarr keeps the version it started
with, even when a plugin's process restarts, until Solarr is restarted.

`rollback` makes the previous version current again, with the source and any `@REF` it
was installed from, so the next `update` follows those; the version it leaves becomes the
previous one, and a second `rollback` returns to where it began. When the version rolled
back to uses an older settings version, the next start gives each of its connections the
settings kept from before the update; changes made to them since the update are lost, and
the command and the log say so. A connection with no kept copy stays unavailable and
unchanged. Rolling forward again converts the settings afresh. When the version rolled back
to would stop other saved connections working, such as a plugin ID it does not provide,
`rollback` names each reason as a warning and still rolls back. Without a previous
version, or when its folder is gone, `rollback` changes nothing and exits 1. `remove` forgets the
plugin; its folder stays until Solarr next starts, which removes it. The connections
saved for it stay, and work again if it is added again. If the plugin folder is not writable, the command names the folder and the
user it runs as.

At each start Solarr makes sure every plugin's folder works with its own Python and
processor. A folder that holds compiled code for another Python, or that the new Python
needs other dependencies for, is rebuilt in a folder of its own beside the old one, which
stays for the Solarr version it was built for. A rebuild uses the plugin's wheel kept in
its folder, or else its recorded commit (or, for a plugin from a folder, that folder,
provided it still has the recorded contents), and the recorded dependency versions. Only a
version with no wheel for the new Python is resolved again, and the log names each change.
On the Python a plugin was installed for, the recorded files are installed exactly, by hash.
On a new one, a dependency kept at its version whose installed file fits the new Python
(a pure-Python wheel always does) installs only its recorded files, by hash, so a replaced
file is reported. A version whose installed file fits only the old Python may take a new
file for the new one, which the log names. Which installed file each dependency came from is read only when
every one is still installed. When its folder is gone, or a dependency is missing from it,
a plugin without compiled packages installs only its recorded files, by hash, and one with
compiled packages is reported rather than rebuilt on a new Python: which of its files may
change cannot be told. A
rebuild refuses a plugin ID another managed plugin now provides, and `update` also one
Solarr provides; so does a start for a folder `plugin check` built. An unreachable package index is reported, never resolved afresh.
All rebuilds at a start share two minutes; Solarr then starts regardless, and the *Plugins*
health check names each plugin that is not ready with the command to run. Its connections
show as unavailable and keep their settings.

`plugin check` loads each plugin the way this version of Solarr will, with the same
rules for plugin IDs as a start, so run it from the new version before switching to it.
It builds a plugin that needs a new folder, beside the existing one, and the next start
uses that folder without building; it never changes `plugins.json` or what a running
Solarr uses. It prints `{"name", "ok", "reason"}` for each plugin and exits 1 when any
would not load, for example because Solarr itself now provides one of its plugin IDs, two
plugins provide the same ID, or a package Solarr shares with plugins, such as pydantic, is
outside the plugin's range.

## Parsing and resolution

Parse a release name without library context:

```bash
uv run solarr parse "Blade.Runner.1982.Final.Cut.1080p.BluRay-GROUP.torrent"
```

Resolve release names or paths against every plausible stored target, or scope
evaluation explicitly when outside provenance already identifies the target:

```bash
uv run solarr resolve "Blade.Runner.1982.Final.Cut.1080p.BluRay-GROUP.torrent"

uv run solarr resolve-path --target tv/show-name \
  "Season 1/E01-02 - Episode Title HDTV-720p Proper"
```

Resolution output preserves the neutral interpretations and every target-local
claim, including the exact stored items it covers. It does not choose a global
winner when a name legitimately matches more than one target.
