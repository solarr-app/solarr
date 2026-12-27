# Changelog

User-facing changes to the Solarr application. Versions follow Semantic
Versioning; before 1.0 a minor release may contain breaking changes, and each
one is listed. How releases are made: [docs/releasing.md](docs/releasing.md).
Changes since the last release: [docs/changelog](docs/changelog).

## [0.8.1] - 2026-12-27

### Fixed

- The manual search dialog, the blocklist, `solarr release search`, `solarr blocklist list` and
  import notifications name an indexer as you named it, instead of by an internal id such as
  `sonarr:indexer:23`. The dialog's filter matches that name too.
- A search that failed because every indexer was unavailable names those indexers the same way.

## [0.8.0] - 2026-12-27

### Added

- Library removals run in the background on the host. A notice shows their progress on every
  page, and more removals can be started meanwhile. `/api/v1/library-removals` starts and
  follows them, and `solarr removal start`, `show` and `list` do the same from the command
  line.

### Changed

- Searching a selection in Wanted clears it once the searches start. Only titles whose
  search was refused stay selected.
- If Solarr restarts while it deletes a title's files, the title stays in the library,
  unmonitored, so that the deleted files are not downloaded again. Remove it again to finish.

### Fixed

- Removing large series with their files no longer times out.
- The rest of Solarr stays responsive while a title's files are deleted.
- Selections in the library and in Downloads clear as soon as a removal starts, so you can
  select more titles while it runs. In the library you can act on them right away.

## [0.7.0] - 2026-12-27

### Added

- When more than one indexer synced from the same Prowlarr is failing, **System → Status**
  suggests checking Prowlarr first. It links to a new
  [troubleshooting guide](docs/setup.md#prowlarr-indexers-fail-together) for indexers that
  fail together, such as behind Cloudflare.

### Changed

- A Newznab or Torznab indexer's timeout can be up to 90 seconds; before, 30 was the most.
  This helps an indexer that needs longer to answer, such as one Prowlarr reaches through
  FlareSolverr. Searches, RSS sync, connection tests and the health check wait that long
  for it. The default stays 10, and other indexers keep their limits. A timeout you had
  already set above 30 now takes effect.
- Plugin authors can mark a setting as the connection's timeout, so that Solarr waits up
  to 90 seconds for it ([guide](docs/plugins.md#rules)).

### Fixed

- When a release's download link fails, an automatic search now tries the next acceptable
  release instead of choosing the same one every time. The release that failed is listed
  under the download's refused releases, and later searches can still choose it.
- A Prowlarr sync no longer resets the timeout set on an indexer in Solarr to 10 seconds.

## [0.6.0] - 2026-12-27

### Added

- **System → Status** shows whether a newer Solarr release exists, with links to
  the upgrade steps and the source code. Open **What's new** for the notes of every
  release you are missing. `solarr updates` lists the same releases. Solarr asks GitHub
  only when you look, at most every few hours. Turn it off there, or with `solarr settings set-update-check --no-enabled`.

### Changed

- Messages about what an action did now appear at the foot of the window instead of above or
  below its control, so they are in view, do not move the page and can be dismissed. This
  covers settings saves, bulk actions, and actions on a row or a title. A message passes by
  itself unless something failed. A refused settings save is still explained beside its form.

### Fixed

- Clearing a selection, or removing the selected titles, no longer scrolls the Library back
  to the top. The same goes for every other list with selection actions, such as Wanted and
  Downloads.

## [0.5.1] - 2026-12-27

### Changed

- The web UI loads faster. Solarr now compresses what it sends, and the main script no
  longer includes a test language that only reviewers use. Together they cut that
  script's download to less than a quarter of its former size.
- Large library answers to apps such as Overseerr and Bazarr are compressed too. Clients
  that do not ask for compression get the same content as before.
- Selecting titles in a long library list responds faster.

## [0.5.0] - 2026-12-26

### Added

- TheTVDB works without an API key of your own, using a key Solarr ships, so anime
  gets its absolute episode numbers with no account. Your own key replaces it. A new
  Solarr starts with TheTVDB beside TMDB and TVmaze. An existing one gains nothing by
  itself: add TheTVDB under **Settings → Metadata sources** and leave the key empty.
  Anime already added from TVmaze keeps TVmaze's numbering. To get the absolute
  numbers, remove it from the library, add it again from its TheTVDB result and
  import its files again; removing it leaves them on disk unless you choose otherwise.

### Changed

- Search on the **Add** page offers a title once when two metadata sources list it
  with the same name and year: the one in your library, or else the one from the
  source that answers first. TheTVDB's results put the title you typed before its
  loose matches.
- Solarr asks TMDB, TheTVDB and TVmaze less often. A search repeated within 5 minutes,
  or a title looked up by an app and then added, is answered from memory, and
  simultaneous requests for the same search or lookup share a single outbound call.
  Compatibility lookups for movies and series already in the library answer from stored
  metadata. Scheduled catalog refreshes check TheTVDB's incremental updates feed once
  per pass and skip full lookups for shows it reports unchanged, while still rescanning
  local files and fetching changed shows and manual refreshes live.
- When TheTVDB refuses or limits a request, the message says whether Solarr's shared
  access or your own key was turned away, and what to do.
- A script that adds a metadata source keyed `tvdb` to a new Solarr now gets a
  conflict, because it is already there. Update or remove it instead.

### Fixed

- Adding a title while its metadata source fails now says why, instead of answering
  with an internal server error. So do series and movie lookups and adds from apps
  that use the Sonarr or Radarr API.
- After you add, change or remove a metadata source, a search you already made is asked
  again instead of showing what the previous sources found.

## [0.4.1] - 2026-12-26

### Fixed

- Series from TheTVDB that were made in another language get their English titles
  and descriptions, where TheTVDB has them, for the series, its episodes and search
  results. The original title is kept as an alias. Series that lost their English
  titles get them back at their next refresh; files already named are not renamed.

## [0.4.0] - 2026-12-26

### Added

- **Settings → Media management → Season packs** lets Solarr grab a season pack when
  only some of its episodes are missing or would improve: every episode (as before, and
  the default), a share of them, or any. The import fills the gaps and keeps each
  file that is already better. `solarr settings set-season-packs` sets it too.
- Series from TVmaze now have their alternate titles: those from the original
  country and those TVmaze gives no country. Releases under an original or romanised
  title, common for anime, are matched and searched for. A series already in the
  library gains them on its next metadata refresh, normally within 30 days or when
  you refresh it yourself. An imported series that TVmaze numbers differently does
  not, because its refresh is refused.
- The custom format test finds the title a release name belongs to and shows when
  it used that title's original language.

### Changed

- A refused season pack says how many of its episodes it would add or improve.
- Importing a season pack, including one grabbed by hand, no longer replaces a file of
  a better quality that the profile does not list.
- Search by hand on a title's page opens its releases in a dialog, as it does on
  Downloads and in Sonarr. They used to appear above the first season, out of sight
  of anyone who had scrolled down to choose an episode.
- The log line of a search that accepts no release counts the refused releases by
  reason and names the one that came closest, with what refused it. Scheduled
  searches log it too, without turning on debug logging.
- A failed search's message is one short line: how many releases it found, and how
  many indexers were unavailable. System status names those indexers.
- The automatic search's summary tells searches that returned no releases from those
  whose releases were all refused.

### Fixed

- A release that names no language now counts as being in its title's original
  language, as in Sonarr and Radarr. Custom formats with a language condition, such
  as TRaSH's *Anime Dual Audio*, match it, and so does a profile's required
  language. A condition that excludes a language now also excludes unnamed releases of
  titles made in it, so some scores go down. Films use this at once; a series does
  after its next metadata refresh, normally within 30 days or when you refresh it
  yourself.
- The Sonarr and Radarr APIs and webhooks give a title's original language
  upstream's id and name, such as 8 and `Japanese`, instead of a provider's code.

## [0.3.1] - 2026-12-26

### Changed

- Solarr has a new logo, a sun rising behind a shelf. The browser tab icon matches it
  and now uses the interface's amber instead of the earlier blue.

## [0.3.0] - 2026-12-25

### Added

- `solarr --output json|text` (short `-o`) chooses how any command prints its
  result. Text shows lists as tables and single items as `name: value` lines.
- `solarr item-file forget` takes `--delete-file`, which also deletes the file.

### Changed

- **Breaking:** `solarr` now prints text when its output is a terminal. Pipes, files
  and `$(…)` still get JSON. A script that reads JSON from a terminal needs
  `--output json`.
- `solarr --help` says what the command is for and groups the commands by area. A
  mistyped command gets a short error that suggests the closest match.

### Fixed

- One release whose download link fails no longer stops the automatic search for
  every item behind it. Only its own item waits before the next try.
- When a torrent file cannot be fetched, the message blames the release's download
  link instead of the download client. The log names a release that could not be
  grabbed, as a warning.
- A release that turns out to hold nothing to import, such as another episode or
  no known video file, is blocklisted. It was grabbed again on the next
  RSS sync or search, and failed again. You can still grab it by hand.
- With file analysis on, a download that is not a readable video is no longer
  imported. Its release is blocklisted, and the queue says why. You can still
  import the file by hand.
- An episode grabbed as `Show S02E11` imports when its file is named
  `Show 2nd Season - 11`. It could be read as season 1 and refused.

## [0.2.0] - 2026-12-24

### Added

- A new Solarr starts with TMDB and TVmaze, so movies and series can be found
  without making an account or entering a key. An existing one keeps its
  sources; removing its saved TMDB credential switches it to the shared access.
- When TMDB refuses or limits a request, the message says what to do.
- A search still shows results when one metadata source fails and another answers.

### Changed

- Movie metadata is refreshed after 150 days instead of 180, within the six
  months TMDB allows it to be kept.
- A script that adds a metadata source keyed `tmdb` or `tvmaze` to a new Solarr
  now gets a conflict, because both are already there. Update or remove them
  instead.

## [0.1.0] - 2026-12-20

First public release. Solarr manages movies and TV in one application.

### Added

- One library, queue, calendar and activity history for movies and series,
  with a web UI for desktop and phone, a native API and a command-line client.
- Acquisition: quality profiles with size limits, custom-format scoring,
  manual and automatic search, RSS sync, a scheduled missing-items sweep,
  season packs, upgrades, proper/repack handling and a release blocklist.
- Import of completed downloads, organizing and renaming of library files,
  and matching of existing files on disk to library entries.
- Integrations: Newznab and Torznab indexers, qBittorrent and SABnzbd download
  clients, TMDb, TVDB and TVmaze metadata, and Jellyfin.
- Compatibility APIs at `/sonarr` and `/radarr` for ecosystem tools, including
  indexer sync from Prowlarr; deliberate differences are listed in
  [divergences](docs/divergences.md).
- Migration from existing Sonarr and Radarr databases, read-only.
- User accounts with built-in roles, a generated API key and a one-time setup
  code for the first administrator.
- Plugins for indexers, download clients and other integrations through the
  `solarr-plugin-api` contract.
- A Docker Compose setup in which one container serves the API and the web UI.
