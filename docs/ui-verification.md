# Focused UI verification

Use this for browser evidence during ordinary UI development. Run from the
repository root with the locked Python/frontend dependencies installed and the
selected Playwright browser available locally.

```sh
uv run python tools/ui_verify.py
uv run python tools/ui_verify.py --route /library --check titles --check layout
uv run python tools/ui_verify.py --route /settings/media-management --check keyboard --viewport phone390x844
uv run python tools/ui_verify.py --route /queue --check queue-selection --viewport phone320x568
```

The command builds the SPA through the existing Vite+ task cache, then serves a
private copy from a fresh native Python host on an ephemeral loopback port.
Each invocation seeds 20 synthetic movie/series targets plus a 160-episode
series. It configures no indexers, metadata providers or download clients (some
checks add their own stubs on loopback) and accepts no existing server URL or
database. It does not use the local staging
deployment or Docker qualification runtime.

This checks the working-tree application and built SPA, not an installed wheel
or container image. Complete distribution qualification remains a separate gate.

## Choose checks

Use `--route` and `--check` repeatedly to select scope; `--help` lists the
available browser and viewport choices. Defaults cover `/library` and the
seeded `/library/tv/bounded-series` with titles, accessibility, layout and keyboard.
With `--role requester` they cover `/requests` with titles, accessibility and layout.

The `requests`, `request-*`, `requester-*` checks share one made-up household
(`specs/requester-fixture.mjs`): it turns **Household requests** on through Settings → Household → Requests by
keyboard, then seeds accounts, requests in every state and stubbed
TMDB, TVmaze, Audible, Newznab and SABnzbd on loopback. The host fetches cover art
over HTTPS only, so the command makes a throwaway certificate with `openssl` and the
host trusts it for that run. Each check signs in as the person it needs, whatever
`--role` says, and fails on an unexpected browser error, sideways scroll or serious
axe finding in any state it pictures.

| Check | What it proves |
| --- | --- |
| `titles` | Selected routes have distinct page titles and exactly one h1, inside the content (`main`) |
| `accessibility` | No serious/critical axe findings on selected routes at the chosen viewport |
| `layout` | Selected routes have no document overflow or serious/critical axe findings at 390px |
| `alignment` | Discover search, Format tester/editor and Provider editor controls align or stack without overlap when help text wraps; Library search keeps Apply beside its input; tab reaches the next control |
| `cutoff-filter` | A Library link for missing and below cutoff is named by the files filter; a keyboard choice replaces it, drops a stale `page`, clears, and restores through Back navigation |
| `keyboard` | The root-folder form can be reached and submitted using the keyboard, using a temporary directory; this always checks that form, regardless of selected routes |
| `loading` | Selected data routes issue real delayed API requests and retain navigation, heading and content; a route with no request fails as unexercised |
| `monitoring` | The all-missing 160-item target hides equivalent Missing; keyboard saves None and All, selected state survives reload, success toast expires, and removal cancellation restores focus |
| `tags` | Keyboard creation and assignment work; the Library Tags button names the tag, its list opens, toggles, clears and closes by keyboard with focus back on the button, and tag URL state drops a stale `page` and restores through Back; referenced deletion explains its refusal |
| `selection-layout` | Library filter fields align on desktop, where 30 tags leave the filters at two rows, and the tag list opens inside the viewport; on phones a title shows before scrolling, filters fold behind Filters and stack once opened; with a title selected a poster click toggles another without navigating and its box shows the pointer, and clearing restores the art's link; Wanted shows no idle selection hint, actions precede long lists, stick below the header from 640px up (and stay above the list on narrower phones) without covering rows, support keyboard confirmation and respect reduced motion |
| `library-removal` | With the library stubbed at the network: removing selected titles is confirmed and frees the selection while the notice counts files; titles being removed cannot be selected, a second removal starts by keyboard and waits its turn, and a reload finds both; a partial failure is named by path, only what failed is retried, and it ends on an empty library; from 640px up, removing or clearing a selection far down the list leaves the reader there; a title and a single file each remove with and without deleting from disk |
| `row-geometry` | At the selected viewport, measured boxes: Discover search cards, QuickInspect, and the compact Add modal fit inside the viewport without overflow; Library list rows keep monitoring state in its own column from 640px up and under the text on a phone; Library, Downloads and History filters fill a phone and size to themselves otherwise; posters keep a 2:3 shape and their size range; an unbroken item title keeps a readable width and wraps inside its cell; an unbroken Blocklist reason, provider name, Wanted title and Cleanup title wrap without widening their tables; nothing overflows. The desktop run also measures the rows and a filter at 639 and 640px |
| `sidebar-pinned` | Desktop only: wheeling a tall Library page scrolls the page column, not the document; sidebar and header stay put, the sidebar reaching the viewport foot with every navigation link reachable; a new page starts at the top and Back restores the position |
| `shell-layout` | At 1440, 1024, 390 and 320px on each selected route: one h1 inside the content and none in the top bar, no sideways scroll, screenshots per width and route. Wide: a title page's top bar leads back to the library, skip link then brand lead the tab order and `/` reaches the top-bar search with the sidebar folded and unfolded. Phone: the bar reads menu icon, logo, search icon, and the icon opens the search focused. At 768px with that search open, a sticky selection toolbar stays below the taller bar |
| `queue-selection` | A long Downloads queue keeps selection actions reachable without overflow; the idle toolbar takes no room and the actions stick only from 640px up; keyboard selection, clear, confirmation cancellation and partial-failure reporting work |
| `file-organization` | Real managed files are grouped by physical path, previewed and selected by keyboard; apply preserves an unselected file and external hardlink, refuses a new collision, retains partial results after reload, and retries with unchanged bytes/record identities |
| `cleanup-review` | A local fake Jellyfin exercises connection setup/test, all-account activity scans, movie/series/anime review, exclusions after reload, and failed-scan recovery; outbound calls are read-only and managed bytes/records remain unchanged |
| `role-access` | The signed-in session's permissions match `--role`; Settings offers the Users section and Tags offers Add a tag only for Admin; a Requester finds Library and Settings not there |
| `requests` | A Requester lands on `/discover` (clean `Solarr` header with no `[Requests]` pill) and their menu has **Discover**, **My requests** (`/requests`) and **Calendar** only; the discovery feeds change by keyboard and mark what is under way, and on a phone the search and feed tabs stay under the top bar and a feed swiped in from far down the open one starts under the tabs; their list shows every status; search by keyboard marks held titles, a result opens in the inspector and Escape returns to it, and the search survives opening a title (`/discover/$kind/$namespace/$value`) and a reload, and says when the source is unavailable; Preferences |
| `request-title` | A film and a season requested by keyboard, with focus on the confirmation; the title stands below its art, the release dates are listed, and the trailer asks nothing of YouTube until played and then loads under the host's content policy; seasons start folded, their episodes are read once when opened and show the host's stills, looking at a season chooses nothing, and on a phone the request bar leaves the last episode clear; a series no source lists yet is shown without a request; a complete title offers no button; the weekly limit's edge; already available, not set up and source unavailable |
| `request-calendar` | The Requester's agenda and month (a phone keeps the agenda), with no library filters or search, and neither another person's request nor a held title nobody asked for |
| `requester-library-link` | Pasted library, settings and add addresses show one "Not found" and send no read beyond the session and request routes |
| `requester-form` | Adding a Requester, each role's summary, making a Viewer one (their session ends), editing limits, with focus kept |
| `requests-admin` | Bare `/requests` in the Frontend shell shows everyone's requests as rows with art, description, who asked and a Remove action, with each row opening its `/discover` page and held titles offering a secondary **Library** link; on `/discover`, Admin opens the compact Add modal pre-filled with configured defaults on an unheld title and sees **Open in Library** on a held title; Settings → Household → Requests shows **Default request limits** and **Default add destinations** with the anime pair |
| `requests-off` | With **Household requests** switched off, an admin still sees **Default add destinations** and can open `/requests` and `/discover`, while seeing no Requests sidebar entry, Requester picker option or Edit requests; an existing Requester sees only "Requests are switched off. Ask your admin." without polling any request route, while still reaching Preferences |
| `health-grouping` | With a fixture health read (three failing indexers, one failing download client), System status shows one "3 indexers failing" row beside the lone client's own row; Enter opens its Details to each indexer's message without document overflow |
| `loading-language` | With reads held back, client navigation draws the thin top route bar and a poster, table-row or title-header skeleton announced as a status; reduced motion keeps the skeleton still with no bar; an immediate read flashes no loader; a reload with the session held back shows the logo splash |
| `remembered-views` | Switching the Library layout and the calendar view remembers each on the signed-in account; a bare link opens on it after reload; a link naming a layout wins and saves nothing; neither page overflows (ADR-0068) |
| `activity-tabs` | The sidebar (or phone drawer) offers one Activity entry, current on `/queue`, `/history` and `/blocklist`, each with its tab current; Enter on the Downloads tab, then Tab and Enter on History, keeps focus on the chosen tab and returns to History with its filter; a title page shows its own History panel; nothing overflows |
| `library-options` | Table and Poster **Options** popovers fit the viewport without overflow; Space shows Size on disk and Enter on Up moves it with focus kept on the moved field; the reordered table and Small, Large and Medium posters draw without overflow, phones also checking Small at 360 and 390px; columns and poster size are saved to the account |
| `background-activity` | With the activity read stubbed at the network: history from before the page loaded is not toasted; the next read resumes from the cursor and toasts three grabs as one batch plus a failure; the batch passes and the failure stays; the top-bar indicator names the running search, opens its panel by Enter inside the viewport, Tab reaches the first link, Escape returns focus to the trigger; nothing overflows |
| `aliases` | On Bounded Series, a title tied to season 2, with releases that state season 1, is added and saved by keyboard (Tab from title reaches its season, then its release season) and held after reload; a second series binding the title makes the editor name it under the row; Save keeps focus after saving, and removing the only title moves focus to Add a title; the removed title is then listed, restored by keyboard with focus on its row, and held again after saving; listed twice, it holds two seasons; the opened editor has no serious axe finding and does not overflow |
| `search-outcome` | With one indexer that refuses every connection, Search pressed by keyboard on an episode and on a movie shows the outcome the host recorded, though it finishes at once; a reload does not bring it back |
| `hand-search` | With the release read stubbed at the network and a grab refused, Search by hand pressed for the last episode on the page opens its releases inside the viewport; a grab by keyboard moves focus to its download link; the last release's refused grab is announced in view of its row; nothing overflows; Escape returns focus to the button and the page to where it was |
| `quality-sizes` | On Quality sizes, where SDTV's "prefer the largest" waits on its maximum, a pointer on the halo's visible ring takes the preference and one on the dot takes the maximum, each moving only its own value, and a minimum just below that maximum keeps its own dot above the halo; browser Back with an edit held asks, and Stay keeps the page and its address; Back while a save is held back shows *Saving your changes* with no serious axe finding and leaves once the save lands |
| `held-controls` | Preferences' Start page Select, its save held back by the browser, keeps focus as a pending trigger that does not open; Parse's mode RadioGroup, its reading held back, is read-only (an arrow moves focus without choosing); Media management's Save naming, once saved with nothing left to save, keeps focus held (`aria-disabled`, `data-held`) and is disabled once focus leaves; no serious axe finding at each; the Start page and naming are put back. Another tab brought to the front is recorded only: headless Chromium keeps `document.hasFocus()` true, so the window-blur path is not exercised |
| `settings-keyboard` | On Quality profiles, Tab reaches the sidebar's Settings groups (on a phone through the Sections drawer opened by Enter) in domain order with Quality current, no serious axe finding; Enter on Integrations opens its first section (`/settings/media-servers`), which it then holds as current |
| `name-refusal` | A format stored as "Verify Größe" makes a new one typed " VERIFY GRÖSSE " refused at its Name field in the browser's own Unicode, with focus on the field and nothing sent; the host refuses the same name; the stored format is removed afterwards |
| `audiobooks` | With audiobooks off, Discover, Library tabs, naming, quality profiles and custom formats name none; switched on in General settings, which adds the Audible source and the Any Audiobook quality profile, all do without a reload. Then, with a stubbed Audible on loopback in place of the host's sources: an audiobook quality profile is made; recordings are found with who read them on Discover (and in the command palette opened from Manage `/library`, telling two apart) and added by keyboard through the compact Add modal; a 40-file book is imported, and loose files are grouped, separated and grouped again by keyboard without losing focus; a deleted chapter reads as Incomplete with the missing file; Library, Wanted, custom formats and the Audiobooks naming scheme are pictured. With a stubbed Newznab indexer and SABnzbd: a hand search says no indexer searches audiobooks and links to them; with the categories set, a sequel is refused with its reason beside the accepted release, which is grabbed by keyboard, keeps focus and shows in Downloads. With a stubbed Audiobookshelf: it is connected and tested, a Cleanup scan filtered to Audiobooks offers the unheard book and not the finished one, only books are judged, only `GET` is sent, and the candidate opens by keyboard. No page overflows and the browser logs no unexpected error |
| `manual-import` | Real files are scanned, a missing folder reports its error, an unmatched file is corrected and the selection imported by keyboard; the source survives, the previewed destination holds the bytes, a second file for the same item is refused, and the page does not overflow |

The fresh host has no account, so the command creates an admin named
`ui-verify` with a random password through the API key and hands both to the
browser as `SOLARR_USERNAME`/`SOLARR_PASSWORD`; the browser signs in with them
on the username and password form, never with the key (ADR-0054). With
`--role editor|viewer|requester` it also creates `ui-verify-<role>` and the browser
signs in as that account; the admin still exists for the first-account
bootstrap. Checks that mutate settings (for example `tags`) fail by design
under a non-admin `--role`. The Docker
runner does the same with its own `verify-admin` account after every host reset.

Every run checks login and that selected routes actually render, saves route
screenshots, and fails on unhandled browser errors, hydration errors or server
5xx responses. A passing generic smoke check does not establish a feature's
specific acceptance, such as filter semantics, monitoring writes or recovery.
Add those assertions to the owning component or browser journey when needed.

## Evidence and lifecycle

Each run writes evidence under `.omc/ui-verify/`: selected scope, source/build
identity, command results and logs. Once the browser starts, it also records
browser JSON, screenshots and a Playwright trace. Keep a report link to the run directory when recording results;
copy evidence needed long term into the owning report's durable artifact storage.

The command stops its own host and removes its temporary database, library and
SPA copy on success, failure or interruption. Evidence is retained. It shares
the pre-push checkout lock to avoid overlapping builds; manual builds/editors
are outside that lock, so finish editing and avoid rebuilding during a run.
Missing dependencies/browser binaries and startup failures are failed checks,
not permission to reuse an unrelated running host. No automatic retries hide
failure results.

## Map the whole application

`tools/ui_map.mjs` photographs every page of a Solarr that is already running, and
the main states a page opens: menus, dialogs, a selection, an opened row. Use it to
look the application over for improvements, and again after a change to a shared
component, which shows up on pages nobody thought to open.

```sh
SOLARR_USERNAME=… SOLARR_PASSWORD=… node tools/ui_map.mjs --url http://127.0.0.1:8989
node tools/ui_map.mjs --url … --only '^settings-' --width 1440 --width 768
```

It writes `.omc/ui-map/<time>/` (or `--out`): `index.html`, one page with every
picture grouped by area; one full-length PNG per scene and width (1440 and 390 px by
default); and `map.json`. Under each picture stands what was measured:

| Kind | What it says |
| --- | --- |
| `off-line`, `unequal-height` | Neighbouring controls that do not share a line or a height |
| `labels-off-line` | Field labels side by side at different heights |
| `row-off-line` | A table row whose cells do not start on one line |
| `heading-off-line` | A button beside a heading, off the heading's first line |
| `current-tab-hidden` | The current tab scrolled out of sight |
| `blank-band` | An empty element that still takes its layout's gap |
| `sideways-scroll` | A page wider than the screen |

The measurements catch what drifts by pixels. Order, wording and wasted space need
someone to look at the pictures. A scene the host has nothing for (no custom format to
edit) is named as *not on this host* and skipped.

It only reads: the browser refuses every request that could write, apart from signing
in and the previews listed in the script, so it can be pointed at a real host. The
pictures then show that household's titles and paths; `.omc/` is ignored by Git, and
they should not leave it.

## When to run more

For acquisition, provider-backed metadata/artwork, import/recovery, complete
browser journeys or release qualification, use the existing
[Docker runner](../docker/web-verify/run-verify.sh) and its fixture stack.
It resets shared qualification state and runs a much broader suite; use a
dedicated checkout when another session uses those paths. Phone journeys and
other browsers require explicit coverage choices. Existing staging can have
real service connections; it is not disposable synthetic test data.
Its specs find controls by their English names, so the pre-push gates run
`tools/check_web_verify_labels.py`, which fails when a spec looks for copy the
English catalog no longer has; names a spec takes from its fixtures are
listed there. Copy a spec compares inside page scripts or builds in
a variable is not read.

Use the local [$solarr-ui-verify skill](../.agents/skills/solarr-ui-verify/SKILL.md)
to select appropriate checks and record their limits.
