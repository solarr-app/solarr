# Changelog

User-facing changes to the Solarr application. Versions follow Semantic
Versioning; before 1.0 a minor release may contain breaking changes, and each
one is listed. How releases are made: [docs/releasing.md](docs/releasing.md).
Changes since the last release: [docs/changelog](docs/changelog).

## [0.18.0b3] - 2027-01-01

### Added

- Configurable host-wide default request allowances per media type under **Settings → Household → Requests** (`PUT /api/v1/requests/default-allowances` and `solarr request default-limits`). New and auto-created Requesters inherit live host defaults per media type without freezing overrides, while per-user custom limits remain supported.
- Inline request-limit summary (`Default` vs `Custom`), per-kind host-default inheritance toggles, and multi-select bulk limit editing and reset (`POST /api/v1/users/bulk-requests`, `solarr user bulk-requests`, `solarr user set-requests --use-defaults` / `--reset-kind`) in **Settings → Household → Users**.

### Changed

- Reorganized **Settings** into six domain-natural groups (**Media**, **Acquisition**, **Quality**, **Household**, **Integrations**, and **General**) with a dedicated **Household → Requests** section (`/settings/requests`) for the Household requests switch, default request limits, and default add destinations, leaving **General** focused on optional media shelves and the API key.
- Flattened the `/settings` index and Settings sections onto `bg-surface` with hairline dividers and responsive two-column form sections, matching Library, Activity, Discover, and Requests. Legacy `/settings/general#requests` links redirect to `/settings/requests#destinations`.

## [0.18.0b2] - 2027-01-01

### Changed

- **Discover**, title pages, and quick-inspect previews no longer display a "No weekly limit" label when a media type has no weekly request limit; finite weekly limits continue to appear as before.

### Fixed

- Horizontal media-type and underline tab strips on **Discover**, **Library**, and tabbed views no longer show a 1px vertical scrollbar on browsers with classic or thin scrollbars.

## [0.18.0b1] - 2027-01-01

### Added

- **Discover** (`/discover`) now supports unified operator intake for Admins and Editors: unheld titles open a compact Add modal pre-filled with configured **Default add destinations** (root folder, domain-filtered quality profile, movie minimum availability, or series numbering), held unmonitored titles add in one click even when defaults are unset, and held titles show **Open in Library**.
- Discovery cards, search results, and spotlight slides now display live local library status overlays for Admins, Editors, and Viewers via chunked batch resolution (`POST /api/v1/library/resolve/batch`). Requesters never call library resolution endpoints.
- Operators can now browse **Discover** across enabled media types without requiring household defaults to be set first: Viewers browse read-only (no request button or weekly quota), Editors can submit and view/remove their own requests, and Admins keep full access.
- **Preferences → Start page** now offers **Automatic** (lands on **Discover** once local setup is complete, or **Library** before setup finishes) alongside explicit **Discover** and **Library** choices, and universal search (`Ctrl`/`Cmd+K`) finds Preferences by searching for "start page" or "starting page". Existing `version: 1` preferences upgrade automatically to `version: 2`, rewriting a saved `requests` start page to `discover`.
- Library view options (poster facts, list facts, and table columns) are now remembered separately per media type, and audiobooks include **Author**, **Narrator**, and **Duration** fields and sort options.
- Added `GET /api/v1/library/resolve`, `POST /api/v1/library/resolve/batch`, and the `solarr library resolve` CLI command (`--media-kind`, `--namespace`, `--value`). `POST /api/v1/requests` accepts optional operator-only override fields (`root_folder`, `profile`, `minimum_availability`, `numbering`; refused with `403` for Requesters), and `GET /api/v1/requests/defaults` is now readable by Editors as well as Admins.
- For unclear usenet audiobook releases, Solarr reads the release's NFO (`t=getnfo`, falling back to `t=info`) to check explicitly labeled narrator, running time, abridgement, and ASIN metadata before grabbing. Requests are cached, rate-limited, skipped for indexers that do not support them, and never block searches when a lookup fails.

### Changed

- **Breaking:** Bare `/requests` now opens the requests list (**My requests** for Requesters and Editors, **Requests** for Admins), while `/discover` is the discovery home. Title and person pages moved to `/discover/{kind}/{namespace}/{value}` and `/discover/people/{namespace}/{value}`. Legacy `/requests?tab=discover` links and `/requests` links carrying discovery query parameters (`kind`, `query`, `feed`, `hideAvailable`) redirect automatically to `/discover`; update bookmarks that expected bare `/requests` to open discovery.
- The standalone **Add** entry has been retired from the Manage sidebar. Existing `/add` links and bookmarks redirect (`replace`) to `/discover` while preserving `kind` and `query` for Admins, Editors, and Viewers; Requesters visiting `/add` continue to receive `404`. The Command Palette stays available inside the Manage console using the shared Add modal, and its fallback search action — along with empty-library and Library-tab add links — now opens `/discover`.
- The **Requests (beta)** toggle in **Settings → General** is now labeled **Household requests** and gates Requester accounts, automatic external Requester sign-in, and weekly limits only. Admins, Editors, and Viewers can always browse **Discover** (`/discover`), and Admins and Editors keep `/requests` open even when Household requests is switched off. The destination panel is now labeled **Default add destinations** and stays visible regardless of the toggle.
- The Frontend header now shows a clean **Solarr** brand mark with no `[Requests]` pill. Operators switch between **Discover** (in the Manage sidebar and phone drawer) and **Manage** (in the Frontend top bar and phone drawer), and clicking a title row in Admin's `/requests` list stays in the Frontend on `/discover/...` with a secondary **Library** link on held titles.
- Both **Discover** and **Library** now use single-select underline tabs (**Movies**, **TV**, and **Audiobooks** when enabled) without an "All" option, keeping the active media type visible on desktop and mobile. On phones, **Hide available** is now a direct toggle beside the Discover search box; **My requests** and **Requests** keep an "All" option as a simple single-select filter.
- The Discover spotlight now highlights one unique title from each discovery feed (Trending, Coming soon, Top rated, and Popular) rather than repeating Trending cards, prefers titles not yet available or requested, labels each slide with its feed, adds smooth pauseable 8-second auto-rotation (pausing on hover, focus, hidden tabs, and reduced motion), and navigates **View details** directly to the title's full page while preserving back-link state.
- **Settings → Quality profiles** and **Custom formats** now group entries by media domain (**Video profiles** / **Audio profiles**, and **Video formats** / **Shared formats** / **Audio formats**) when more than one quality domain is enabled on the host.
- Square cover artwork (`1:1`) is now preserved across Library, title pages, and Discover/Requests surfaces for media types that use square covers (such as audiobooks), while movies and TV continue to render as `2:3` posters.

### Fixed

- When `ffprobe` exits non-zero without stderr at `-v error` (for example, older FFmpeg builds that report unsupported codecs only at warning level), Solarr retries once at `-v warning` to surface the real diagnostic message instead of only `ffprobe exited 1`.
- Repeated pre-import `ffprobe` failures on an unchanged file now back off exponentially instead of re-probing and logging a warning every minute, while retrying immediately if the file or `ffprobe` changes and keeping the held status visible in the queue.
- Disconnecting from `/api/v1/events` while events or keepalives are in flight no longer logs an unhandled `ExceptionGroup` (`anyio.BrokenResourceError`) or leaks the change-feed subscription.

## [0.17.1] - 2026-12-31

### Fixed

- Requests title pages with overflowing exploration shelves (such as **More like this** or a collection) no longer widen the page horizontally into an empty area to the right.

## [0.17.0] - 2026-12-31

### Added

- Household members can sign in with their Jellyfin username and password or Quick Connect (when enabled on the server) without a separate Solarr password. Admins can import, link or switch linked accounts back to a local password in **Settings → Users** or with `solarr user` (`external-sign-in`, `import-list`, `import`, `link`, `unlink`). Automatic first-sign-in creation is on by default for the **Requester** role whenever **Requests** is enabled; **Settings → General** reminds admins to review or turn it off when enabling Requests with a media server connected.
- Requests title pages now show exploration shelves below the hero and season or edition details: cast and crew, collections and book series (marking the current title), recommendations and similar titles, plus a details panel with tagline, language, country, movie budget and box office, and external links.
- Person pages in Requests show a person's portrait, collapsible biography, external links, and a filterable, sortable credits grid with availability and request badges.
- Downloading requests show transfer progress (bar and percentage) on the Requests pages once reported by the download client, and active searching or downloading requests refresh more frequently.
- Solarr can be installed as a standalone web app (PWA) on desktop and mobile browsers.
- When an automatically grabbed release fails import and is blocklisted, Solarr searches again for its still-unmet monitored items (up to two follow-up searches per title in 24 hours).

### Changed

- `/requests` and request title pages now use a dedicated top-bar requesting shell without the admin sidebar, global search bar, activity monitor or live status indicator. Admins have a link in the top bar to return to the admin console, and Requesters see the same streamlined layout across all of their pages.
- On desktop, a title's quick-inspect preview opens as a popover anchored beside the selected card instead of an inline side column, avoiding grid layout shift and keeping background scrolling unlocked.
- Submitting a title request now confirms immediately instead of waiting for scene-numbering lookups or a full page reload, running scene-numbering enrichment alongside the background search.

## [0.16.0] - 2026-12-31

### Added

- Requests can be removed. Requesters remove their own from **My requests**, a title's page or its season list; admins remove any from **All requests** or with `solarr request remove <id>` (`solarr request list` now shows the `ID`). The title stays in the library, downloads continue, and the request still counts toward the weekly limit.
- The Requests page can show several media types at once, such as movies and TV without audiobooks, in Discover, search and the request lists. Your choice in Discover is remembered with your account.
- Solarr reads the running time, abridged or unabridged, ASIN and more forms of narrator credit from audiobook indexer descriptions that label them, so it can reject the wrong recording before downloading. It also reads `Reader:` as a narrator in release names.

### Changed

- Requesting a title shows a short confirmation instead of a notification that follows the search. On phones, the title's preview closes once the request succeeds.

### Fixed

- An automatic audiobook search no longer grabs a release for a book when its name fits another book in your library with a longer title, such as "George Orwell's 1984" beside "1984". It still does when the ASIN, running time or narrator shows that the release is the shorter-titled book.

## [0.15.0] - 2026-12-31

### Added

- Solarr can tell Jellyfin and Audiobookshelf when files in your library change, so new titles show up without waiting for their own scan. Turn on **Update library** on the connection under Settings → Media servers. [How it works](docs/setup.md#show-new-files-in-your-media-server).
- Prowlarr can sync audiobook indexers, including those that carry nothing else. Add Solarr to Prowlarr as a **Readarr** application with the address `http://solarr:8989/readarr` ([setup](docs/connecting-apps.md#audiobooks)).

## [0.14.0] - 2026-12-31

### Added

- Episodes show a thumbnail, in the library and on a series' request page, when TVmaze or TVDB has one. Series already in the library get theirs at their next metadata refresh.
- In the library, episodes also show their description. Press anywhere on an episode to read all of it and see its file.

### Changed

- **My requests** and **All requests** show each title with its cover and description. Press anywhere on a row to open it; a title removed from the library opens its request page.
- Seasons start folded, in the library and on a series' request page, so a long series takes less scrolling.
- A title's page, in the library and for a request, is flatter: plain lines instead of boxes inside boxes. On phones and in narrow windows its content uses the whole width, so more of it fits on the screen.
- On phones, pull a drawer down to close it, such as Filters, a title's preview or a confirmation.
- On phones, the top bar is more compact: the menu button is the same icon as on desktop instead of the word **Sections**, and a title's page no longer repeats the way back to the library.
- The media type stands first on the Requests pages, before the search. On phones its button says what you are looking at, such as **All** or **Movies**, and opens the filters.
- On phones, search and filters on the Requests pages are back at the top, and stay in view while you scroll.
- On phones, swipe between request statuses the way you swipe between Discover's lists.
- On Discover, a title's preview opens with its details already loaded: Solarr reads them ahead for the titles on screen.

### Fixed

- **Coming soon** now lists audiobooks. Solarr asked Audible for an order it does not offer, so they always failed to load.
- On phones, dialogs and drawers such as the confirmation for removing a title stay within the visible part of the screen, clear of the browser's toolbar and keyboard.
- On phones, **Back to discovery** keeps the keyboard focus on the page.
- The top bar says **Reconnecting** only when Solarr cannot be reached. Behind a proxy that holds back live updates it stayed there although everything worked.

## [0.13.0] - 2026-12-30

### Added

- When Requests is enabled, administrators can browse titles and make unlimited requests using the configured defaults.
- Discover loads more titles as you scroll. You can also use **Load more** from the keyboard.
- Progress notifications let you follow a request through search and see the outcome while you continue browsing.

### Changed

- **Discover** and **My requests** now have separate tabs. Filter requests by status or media type, or search by title. Administrators can also search by requester in **All requests**.
- Select multiple TV seasons from a vertical checklist and expand seasons to read episode summaries. The preview drawer also shows episode summaries and uses audiobook covers when backdrop art is missing.
- **View details** opens the featured title. Clicking the play icon in a trailer preview starts playback.

### Fixed

- Audiobook searches can use an explicit narrator credit from an indexer's release description to distinguish recordings with the same title.

## [0.12.0] - 2026-12-30

### Added

- Requesters can browse trending, popular, upcoming and top-rated movies, series and
  audiobooks, hide what is already available, and look at a title without leaving the
  list. On a phone, swipe between the lists.
- A title's request page shows its backdrop and trailer, every season's episodes with
  their descriptions, a movie's release dates, and an audiobook's narrator, publisher and
  series. A trailer loads from YouTube only after you press Play.
- Plugins that provide metadata can offer lists to browse ([how](docs/plugins.md)).

### Changed

- Requesters choose seasons on each season's tab, or all missing ones at once.
- Titles with an apostrophe, `&`, an accent or dotted initials, such as *Ocean's
  Eleven* or *Amélie*, are now also searched as release names often spell them (*Oceans
  Eleven*, *Amelie*). This finds more releases for films, audiobooks and series, and
  can take one more request per indexer.

### Fixed

- Searching for an audiobook whose title names its author, such as *George Orwell's
  1984*, no longer sends the name twice, which made some indexers find nothing.

## [0.11.0] - 2026-12-30

### Added

- Turn on **Requests (beta)** under Settings → General to let people at home request
  movies, TV seasons and audiobooks without browsing your library. Requesters can
  check availability and follow their own requests. The beta is off by default.
  See [Let others request titles](docs/setup.md#let-others-request-titles).
- Admins can see everyone's requests on the **Requests** page. Set permissions and
  weekly limits under Settings → Users. Choose default root folders and quality
  profiles under Settings → General → Requests, with separate defaults for anime.
  You can also manage requests through `solarr request` and `/api/v1/requests`.
- Choose **Standard**, **Daily** or **Anime** numbering when adding a series, on
  its page or in bulk in the Library. Numbering affects indexer categories and
  new filenames. The CLI supports `solarr library numbering` and `--numbering`
  on `library add` and `library bulk-edit`.
- **Numbering to review** lists existing series whose metadata suggests a
  different numbering scheme. Solarr leaves the choice to you.
- Audiobook searches and feeds use the author, title and language supplied by
  indexers, even when the release name omits the author. Solarr also recognises
  more narrator credits in English, German, French and Spanish.
- Solarr checks an audiobook's advertised running time before downloading it.
  If the release is clearly too short or too long, the rejection shows both times.

### Changed

- After a lookup or refresh, TVmaze animation titles show the Animation genre
  in the library and Sonarr-compatible API. Japanese animation also qualifies
  for suggested Anime numbering.
- Sonarr-compatible clients can set `seriesType` when adding or updating a series.
  Omitting it selects `standard`, as in Sonarr.
- Conflicting author, title or language information stops automatic audiobook
  downloads. You can still grab the release manually unless every stated
  language differs from the book's.
- Solarr matches dramatised and full-cast releases to the corresponding production
  and rejects them for single-narrator readings. For a production, an unmarked
  release needs a matching narrator or ASIN for automatic download.
- Audiobook matching recognises possessive author names and equivalent numbers
  such as `11`, `XI` and `Eleven`. Rejections explain when a release contains
  several books or only part of one.

### Fixed

- Anime added or requested in Solarr now uses anime numbering and searches,
  just like anime imported from Sonarr.
- Updates through the native API or `solarr series update` preserve numbering
  when you omit it.
- Audiobook matching recognises `DEU` (German) and `ROM` (Romanian). It no longer
  treats sizes, bitrates, disc counts, running times or part numbers as title
  numbers. For example, `Station [11 CD MP3]` no longer matches *Station Eleven*.
- Days from adjacent months are easier to read in the calendar's month view.

## [0.10.0] - 2026-12-29

Mostly improvements to audiobooks, which are still a beta that starts switched off. The change
to links in SABnzbd downloads also applies to films and series.

### Added

- An audiobook that lost some of its files is downloaded again whole, by the automatic search
  or RSS sync, once the files have been gone for a day. Any release that is no worse than what
  is left can replace it. This includes a chapter you deleted on purpose: stop monitoring a
  book to leave it as it is.

### Changed

- The default folder of an audiobook you add now ends in its ASIN, as in
  `Dune {Scott Brick} [B002V1OF70]`, so that Audiobookshelf knows the recording without a
  manual match. Existing books stay where they are, and naming you saved is kept:
  [what to do for those](docs/setup.md#audiobookshelf).
- Files inside a linked folder of a finished SABnzbd download are no longer imported, for
  films and series too. Links are never followed.

### Fixed

- Switching audiobooks on adds an editable **Any Audiobook** quality profile when there is no
  audiobook profile yet, so a first book can be added at once. A host that already has
  audiobooks on without one gets it when it next starts.
- Manual import records an audiobook of one file where it is when the file already lies in its
  book's folder under another name. It used to put a second copy beside it, which a player such
  as Audiobookshelf can show as a book of twice the length. Organize can rename the file
  afterwards.
- A link in a finished SABnzbd download is no longer dropped without a word when its target is
  missing. An audiobook with a link that may stand for chapters is held, so a shorter set no
  longer replaces a complete one. A film or series download with nothing but links to import is
  held too, and one that imports the rest names the links it left out.
- Adding or assigning a title with a quality profile it cannot use names the profiles it can,
  or says that one must be added.
- The setup checklist asks for a quality profile for films and series as well, when there is
  only one for audiobooks.

## [0.9.0] - 2026-12-29

Solarr can now manage audiobooks. This is a beta and starts switched off: until you turn on
**Settings → General → Audiobooks (beta)**, or run `solarr media-kind enable audiobook`,
nothing about audiobooks is shown or searched for. [Setup guide](docs/setup.md#audiobooks).

### Added

- With audiobooks on, find and add a recording from Audible, seeing who wrote and read it and
  whether it is abridged. Audible is added as a source the first time you switch them on.
  Switching off hides audiobooks, still finishes a download already sent, and deletes nothing.
- Monitored audiobooks are searched for, downloaded, imported and upgraded automatically.
  Unmonitor a book to stop that for it.
  - Indexers have an **Audiobook categories** setting: blank means `3030`, `none` means never.
    An indexer synced from Prowlarr is not searched for audiobooks until you set it.
  - A download is checked before it is placed: it must be one book without gaps in its
    chapters, of the recording's length and language. One that cannot be checked is held for
    you, and present files are only replaced by files that were read and fit.
- Manual import takes audiobooks, one `.m4b` or a book of many files, which is imported whole.
  Books are filed by author, series and book, as Audiobookshelf reads them. Quality profiles
  and naming have audiobook settings. Organizing a book of several files is not supported yet.
- Connect **Audiobookshelf** under Settings → Media servers, with an administrator's API key,
  and Cleanup shows the audiobooks nobody has listened to. Solarr only reads from it.
  [How books are matched](docs/setup.md#audiobookshelf).
- Audiobook imports and upgrades are announced, and the webhook has a third payload format,
  **Solarr**, which is the same for every kind of media.
- The Monitoring menu of a series already in the library offers **Future episodes**: it
  monitors the episodes that have not aired or have no date, and unmonitors the rest,
  including specials. `solarr library monitoring TITLE --preset future` does the same.
- The native API reports and switches optional media kinds (`/api/v1/media-kinds`), lists every
  file of an item (`parts`) and whether some are missing (`incomplete`), and has a `domain` on
  quality profiles and definitions, `video` or `audiobook`.
- For plugin authors: indexers can state a release's categories and decline a media kind, a
  setting can belong to one kind, and notifiers and media servers name the kinds they support
  ([guide](docs/plugins.md)).

### Changed

- **Breaking:** a custom format in the native API now lists the media kinds it applies to in
  `media_kinds`. An empty list no longer means every kind; sent, it means `movie` and `tv`.
  Existing formats are converted and work as before. Update an API client that reads the empty
  list.
- **Breaking:** a media-server plugin that names only `movie` or only `series` among its
  capabilities is now used by Cleanup for that kind alone. One that names neither, such as
  Jellyfin, is used for both, as before.
- A Sonarr or Radarr client can remove only the downloads its own queue lists. Remove a
  download whose title is gone from the library in Solarr itself.
- Library's tag filter is one **Tags** button that opens a list, so the filters stay the same
  height however many tags you have. *Missing monitored items only* and *Existing files below
  cutoff only* are one files filter: *Any files*, *Missing files* or *Below cutoff*. Links and
  remembered filters work as before.
- A search over all media says in one line which kinds have no metadata source, instead of
  showing an error for each search.

### Fixed

- Organize no longer fails with a server error on mounts that give files very large inode
  numbers, as mergerfs can.
- Sizes in the Library, in Cleanup and on a title's page leave out files that are missing, and
  a file that two episodes share counts once on its title's page.
- After grabbing a release by hand, focus stays on its row instead of jumping to the dialog's
  close button.
- Adding or changing a title with the offline CLI (`--database`) saves nothing when its path is
  refused; before, the title was saved without it.
- Large pages of the Sonarr and Radarr compatible history lists take far fewer database
  queries.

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
