# Design

## Source of truth

- Status: Active
- Last refreshed: 2027-01-01
- Primary product surfaces: Frontend (`/discover`, `/requests`), Manage console
  (`/library`, wanted, calendar, queue, history, import, cleanup, settings, system),
  and media detail.
- Evidence reviewed: `PLAN.md`, `frontend/README.md`,
  `frontend/src/design/tokens.css`, `frontend/src/ui`, `frontend/src/shell`,
  `frontend/src/features`, ADR-0030, ADR-0031 and ADR-0036.
- This document extends the accepted semantic-token and owned-component rules. It does
  not create a second design system.

## Brand

- Personality: calm, exact, capable, and quietly technical.
- Trust signals: truthful state, visible provenance when useful, explicit consequences,
  accessible controls, and consistent operational language.
- Avoid: entertainment-site ornament, dashboard decoration without meaning, hidden
  state, raw implementation vocabulary, and dense evidence in the primary reading path.

### Mark

The shelf-sun mark (a maintainer decision; it replaces the half sun on a horizon from
UX walkthrough finding R11), owned by `SolarrMark` in
`frontend/src/ui/logo.tsx`; any other surface (a splash, an empty state) imports it.

- Meaning: a sun rising behind the spines on a shelf. Spines can be books, records or
  film cases, so the mark names no media type and a new one never dates it. Keep film,
  television and play symbols out of it: Solarr manages media, it does not play it.
- Construction (16px grid, one drawing for every size): five spines 2 wide and 1 apart
  from x 1, tops at y 9, 7, 10, 8 and 11, standing on y 15; behind them a disc of
  radius 6 on (8, 7), cut 1 unit clear of every spine. Flat, no gradients or outlines.
  Every straight edge lands on a whole pixel at 16px. The cut is part of the path, so
  the gap shows whatever surface is behind the mark.
- Colour: the sun takes the accent token, the spines the ink (`fg`) token, so
  light, dark and high contrast need no variants; forced colours draw it all in
  `CanvasText`. The favicon has no tokens: it
  carries the light and dark token values behind `prefers-color-scheme`, and the
  `.ico` fallback uses mid tones (`#d97706` / `#71717a`) that hold on either tab.
  `favicon.svg` is the mark shape for shape and token colour for token colour
  (`logo.test.tsx`); redraw the `.ico` by hand when the mark or the accent changes.
- Clear space: at least a quarter of the mark's size on every side; the sidebar gives
  it 12px to the name. No container, badge or circle behind it.
- Naming: beside the visible "Solarr" the mark is `aria-hidden`; alone (the folded
  rail) it is `role="img"` named for what its link does, "Solarr home". The
  Manage brand links to the account's start page (`/discover` under Automatic
  once setup is complete, `/library` while setup is incomplete or chosen), and
  the Frontend brand links to `/discover` with no `[Requests]` pill badge; neither
  links home on sign-in, where home would lead straight back.

## Product goals

- Goals: make the daily media-management loop fast to scan and safe to act on at phone
  and desktop widths; unify movies and series without flattening their real differences;
  keep configuration powerful without making every page feel like a settings form.
- Non-goals: a visual rebrand, a streaming-catalog experience (the Frontend
  `/discover` and `/requests` surface is the deliberate exception below), new
  backend capability, or approximating host facts in the browser.
- Success signals: no document-level horizontal overflow; primary row identity, state,
  selection, and action are available without sideways scrolling on a phone; long titles,
  paths, release names, and translated copy remain readable; every route has one clear
  page title.

## Personas and jobs

- Primary personas: self-hosters maintaining one household library and operators
  maintaining a larger shared host.
- User jobs: see what needs attention, find or add a title, inspect and act on missing or
  queued items, and configure the host safely.
- Key contexts of use: quick phone checks, tablet use from a sofa, and longer desktop
  configuration or troubleshooting sessions.

## Information architecture

- **Two intentional surfaces (Frontend vs Manage):** Solarr pairs a sleek
  daily-driver **Frontend** (`RequestsShell` — `/discover`,
  `/discover/{kind}/{namespace}/{value}`, `/discover/people/{namespace}/{value}`,
  and `/requests`) with a calm back-office **Manage** console (`AppShell` —
  `/library`, wanted, import, calendar, activity, cleanup, settings, and system).
  The Frontend carries a clean **Solarr** mark (no `[Requests]` pill) and omits
  the operator sidebar, command palette, activity monitor, and live indicator.
  Admins, Editors, and Viewers can always browse **Discover** even while
  **Household requests** is switched off, and switch symmetrically between
  **Discover** (in the Manage sidebar and phone drawer) and **Manage** (in the
  Frontend top bar and phone drawer). Bare `/requests` opens the requests list
  (**My requests** for Requesters and Editors, **Requests** for Admins); clicking
  a row in Admin's list opens its `/discover` page inside the Frontend shell,
  with a secondary **Library** link on held titles. **Preferences → Start page**
  offers **Automatic** (lands on `/discover` once setup is complete, `/library`
  beforehand), **Discover**, and **Library**.
- Primary navigation (Manage): daily operation first (library, wanted, import,
  calendar, activity, cleanup), configuration second (settings, system), with
  **Discover** linking to the Frontend. `/add` is retired from the sidebar and
  redirects (`replace`) to `/discover`, preserving `kind` and `query` for
  operators while Requesters keep receiving `404`.
- **Single-kind Library tabs, `1:1` square covers, and Quality grouping:** Library
  uses Discover's full-width underline section tabs (**Movies**, **TV**, and
  **Audiobooks** when enabled) with no mixed **All** tab; each media type keeps
  its own remembered view options (`views_by_kind`) and kind-applicable fields
  (movies and TV keep `2:3` posters, while audiobooks use `1:1` square covers
  with **Author · Narrator · Duration** facts). When more than one quality domain
  is enabled, **Settings → Quality profiles** groups profiles by domain (**Video
  profiles** / **Audio profiles**) and **Custom formats** groups formats into
  **Video formats**, **Shared formats**, and **Audio formats**.
- Activity is one entry over Downloads, History and Blocklist, shown as tabs above
  each of them, as Sonarr and Radarr group Queue, History and Blocklist under
  Activity (`PageSidebar`). The tabs are links styled as tabs with
  `aria-current`, not a tab widget: each keeps its own address (`/queue`, `/history`,
  `/blocklist`) and URL filters, so bookmarks still open, and a tab returns to the
  filters it was left with. A title's own history is a panel on its page, read from
  the host narrowed to that title.
- Core routes/screens: the routes listed in `frontend/src/shell/navigation.ts` and
  `frontend/src/features/settings-sections.tsx`.
- Settings is six domain-natural groups: **Media** (Media management, Metadata
  sources, Tags), **Acquisition** (Indexers, Download clients), **Quality**
  (Quality profiles, Custom formats, Quality sizes), **Household** (Requests,
  Users), **Integrations** (Media servers, Connect) and **General** (Optional
  media shelves, API key). Sections keep Sonarr's and Radarr's names and merge
  where they merge: root folders, naming and file/library options are Media
  management, and the search schedule sits on Indexers as RSS sync does in
  Sonarr's Indexers › Options. Household requests (on/off switch, host-wide
  default request limits, and default add destinations shared with Discover
  quick-add) lives on **Household → Requests** (`/settings/requests`), leaving
  **General** focused on optional media shelves and the API key. `/settings` is
  a flat index directly on `bg-surface` — hairline-separated group sections
  holding clean clickable tiles (never cards inside cards), led by the setup
  checklist while anything required is missing. A quality profile is one of its
  steps: a new host has none, and the editor offers named starting points
  ("HD-1080p", "Ultra-HD") instead of the host installing profiles nobody chose,
  so an existing or migrated host gets nothing new. A page that cannot go on
  without a setting links to it. While the reader is in Settings, the unfolded
  sidebar lists the six groups beneath its entry as links, each opening its
  first section and current on all of them; a section page keeps the position
  and width of every other page, as a column of its own beside the content
  pushed it a second column to the right. A section page is headed by its group
  ("Media") over an underlined tab bar of the group's sections, so the section
  is named once, by the current tab; the browser tab reads "Media management ·
  Media" (or just "General" for a singleton group whose group and section share
  one name). Group labels among the sidebar's links read as links themselves, a
  third level nested it too deep, and a "Group / Section" heading repeated the
  tab beneath it. The folded rail and the phone bar have no room for the
  groups, so there the tab bar leads with All settings. Settings, System and
  Activity share the one tab bar. Settings sections render directly on
  `bg-surface` using two shared flat primitives (`SettingsListSection` for
  tables/lists with description and primary action inline above the list, and
  `SettingsSplitSection` for hairline-separated forms/toggles using a
  two-column layout from `xl:` up and stacking below), preserving accessible
  named regions and headings without outer card boxes or stacked panels; an
  empty list says what is missing ("No indexers yet"). Moved addresses redirect
  with `replace` (including `/settings/general#requests` →
  `/settings/requests#destinations`). What is not administration is not here:
  Preferences (every role's own default views) is in the account menu, and
  Parse a release, which configures nothing, is a System page beside Status
  and Events.
- Content hierarchy: page identity in the content; section identity in panels; primary
  state and actions before technical evidence; destructive actions separated from the
  ordinary flow.
- Shell layout (maintainer 2026-10-11; chosen over a full-width Sonarr-style
  bar and a centred command-palette search): the sidebar runs the full height with
  the logo at its top; the top bar spans only the content column and holds global
  things only. Library search leads it as an inline box showing its `/` shortcut,
  the same whether the sidebar is folded or not; where there is a way back (a title
  page's "‹ Library") it comes first. Activity,
  live status and the account trail it. Below the 64rem shell breakpoint the bar is
  the Sections menu as the sidebar's icon, the logo, then a search icon,
  activity, live status and account. The icon (or `/`) opens the field under the bar
  with the cursor in it; Escape, choosing a match or a new page puts it away, focus
  returning to the icon. `/` never fires inside an open dialog or mid-composition.
  What sticks below the bar (the selection toolbar) follows its measured height.
- Every page opens its content with exactly one `h1`, its name, with the page's
  primary actions beside it (`PageHeader`/`PageActions`). An action that adds to
  a list (Add a profile, New format, Add indexer) belongs to that list instead:
  it sits in the list panel's `actions`, top right of the panel, on every
  settings page alike. A setting is known to a person by its name: an editor
  asks for a name and never for the host key, which the host derives on create
  and keeps through renames. A route declares its page name once, through
  `staticData`, and it also names the tab. A title page draws its own
  `h1` — the name with its year — at the top of its header panel above the poster
  and key facts, its title actions beside it.

## Design principles

1. Action before evidence: a narrow row shows what it is, what state it is in, and what
   can be done; supporting facts remain one disclosure away.
2. One fact, one place: do not repeat the page heading in the first panel, duplicate host
   metadata, or restate backend translation rules in the client.
3. Honest compression: hide redundant or low-value presentation, never invent a value
   or silently discard an operationally relevant one.
- Tradeoffs: desktop keeps information-dense real tables; narrow screens use compact
  ledger rows and definition lists so relationships remain explicit without horizontal
  hunting.

## Visual language

- Color: the existing semantic palette. Light anchors are Canvas `#fafafa`, Paper
  `#ffffff`, Ink `#09090b`, Muted Ink `#63636e`, Amber accent `#b45309`, and Rule
  `#e4e4e7`; dark and high-contrast values remain token-owned.
- Typography: system sans for interface and reading text, system monospace for measured
  values, paths and user-facing slugs, and the existing label/title/heading/display scale. Hierarchy
  comes from role, measure, and spacing rather than a new display font.
- Spacing/layout rhythm: the existing density tokens drive controls, rows, and panels.
  Prefer `gap-2`, `gap-3`, and `gap-4`; descriptions use a readable prose measure.
- Alignment: what reads as one line sits on one text baseline — a table row's
  words, pills, checkboxes and buttons, and a heading with the actions beside it. Align
  with `items-baseline`, not `items-start`; a control whose first thing is an icon
  carries `baseline-strut`, and a 36px control on a line of text takes `-my-1.5` so it
  does not stretch the line. Settings that stand side by side each have a label above
  the control, at one height. A checkbox's box starts where the fields start, and stays
  on the first line of a label that wraps. An element that is empty for now leaves the
  flow, since its layout's gap would still show as a blank band. Cards beside each other
  are equally tall and start each part on one line, through a subgrid: a
  poster card is art, a title of at most two lines, then its facts, led by the year.
- Shape/radius/elevation: restrained small/medium radii, borders for structure, and
  elevation only for overlays or genuinely raised surfaces.
- Motion: short state transitions only; all motion continues to resolve to zero under
  reduced-motion preferences.
- Imagery/iconography: posters are the one visual anchor tying films and series together.
  Wide backdrops belong to the Requester's pages only (the spotlight, the inspector and a
  title's page); Library and every other operator page stay on posters. A backdrop fades
  into the surface it sits on and is decoration: words stand below it, or on a wash solid
  enough to read them over any picture. On a title's page and in the inspector a missing
  one leaves an accent band, and one that fails keeps the height it had. Icons label
  controls or state and never decorate empty space.

## Components

- Existing components to reuse: every primitive exported by `frontend/src/ui`, the
  responsive shell, status tones, posters, disclosures, and shared state patterns.
- New/changed components: `DataTable` gains a narrow ledger presentation while retaining
  the desktop table; shared title, panel, dialog, field, and action layouts gain explicit
  narrow-width wrapping and sizing.
- Variants and states: table columns identify primary, supporting, or narrow-hidden
  content; secondary facts may collapse under a native, keyboard-operable disclosure.
- Token/component ownership: tokens stay in `frontend/src/design/tokens.css`; accessible
  interaction and responsive presentation stay in `frontend/src/ui`; features supply
  content priority and translated labels.

## Accessibility

- Target standard: WCAG 2.2 AA, with the existing high-contrast theme retaining its AAA
  text-pair targets.
- Keyboard/focus behavior: every action, disclosure, scroll region, popover, modal, and
  drawer is reachable and has visible focus; React Aria remains wrapped by owned UI
  primitives.
- Contrast/readability: semantic status always includes text; long human text wraps by
  words where possible, while opaque identifiers and paths may break anywhere.
- Screen-reader semantics: desktop tabular data remains a real table; narrow ledger rows
  use lists and labelled definition pairs rather than visually rearranged table markup.
- Reduced motion and sensory considerations: preserve the existing motion tokens and do
  not use color, animation, or poster artwork as the only carrier of meaning.

## Responsive behavior

- Supported breakpoints/devices: validate 320x568, 390x844, 768x1024, 1024x768, and
  1440x900. Dense data changes presentation below 48rem; navigation changes at the
  existing 64rem shell breakpoint.
- Layout adaptations: controls stack to full available width on phones; panel padding
  tightens through tokens; long page headings wrap fully without widening the viewport
  or pushing a title's poster aside;
  dense table rows become ledger rows with secondary facts collapsed; calendar keeps
  its agenda fallback.
- Touch/hover differences: no action depends on hover, primary touch targets remain at
  least 24x24 CSS pixels, and row actions do not require horizontal scrolling.

## Page patterns and visual hierarchy

Keep these structural rules consistent across every feature surface:

- **Tab and filter hierarchy (no nested pills or double underlines)**:
  - Top-level section tabs (Activity, Settings, System, Requests) use underlined tabs
    on one horizontal rule (`SectionNav` or `Tabs variant="underline"`).
  - Secondary view/status slices inside a tab (Discover feeds, Requests statuses) use
    pills (`RadioGroup variant="pills"`, or a pill strip with a sliding indicator on
    swipeable mobile feeds).
  - Media-type switches (`All | Movies | TV | Audiobooks`) use segmented controls
    (`RadioGroup variant="segmented"`).
  - Never stack pill tabs directly above pill filters, or underline tabs above
    underline tabs.
- **Surface framing (no cards inside cards)**:
  - Primary browse, list, and settings tabs (Library, Wanted, Activity,
    Discover, Requests, and Settings) place their controls, forms, tables, and
    mobile cards directly on the page surface (`bg-surface`) using hairline
    dividers rather than wrapping entire tabs or stacked settings forms in
    heavy `Panel` cards.
  - Reserve `Panel` for distinct raised operational cards where elevation
    carries structure (e.g., a Seasons checklist on a title page or the setup
    checklist).
  - In **Settings → Household → Users**, Requester rows display their effective
    request limits (`Default` vs `Custom`) inline and support multi-select
    bulk limit editing and reset to host defaults via the shared
    `SelectionToolbar`.
- **Consistent filter bar across desktop and mobile**:
  - **Desktop**: Row 1 opens with the segmented media-type switch, so that what is
    listed is the first thing read, then the search/filter input (`flex-1`); Row 2 places the primary slice
    pills on the left and secondary toggles/quotas on the right. Sibling tabs share
    this layout so controls stay in the same position when switching tabs.
  - **Mobile (`< 48rem`)**: a button that reads the media type listed (`All`, `Movies`; it opens
    the filters in a `BottomSheet`) and the search input after it stay below the top bar while
    the list scrolls (`PhoneFilterBar`), with the primary slice pills stuck under
    them, changed by a tap or by swiping the list (`SwipePager`). Do not fix search to the
    foot of the screen: phone browsers move it with their own toolbar and keyboard.
- **Rows that stand for a title** (a request, an episode) show its art, its name, how it
  stands, a line of plain facts and two lines of its description, and open it from
  anywhere on the row (`RequestList`). A table of columns is for comparing values.
- **Badges, imagery, and honest action copy**:
  - Reserve badges/pills for operational status (`Available`, `Partly available`,
    `Downloading`, `Searching`); render descriptive metadata (genres, credits, year,
    runtime) as plain inline `FactLine` text rather than a wall of pills.
  - For audiobooks without a wide backdrop, fall back to the cover art as the
    QuickInspect backdrop.
  - Media preview overlays (e.g., trailer gate) must make the play icon itself
    clickable and start playback in one click (`autoplay=1`).
  - Action labels must match what the press actually does: use **View details** when
    opening an inspector, and **Request …** only when submitting a request.
- **Multi-item selection lists**:
  - When selecting across many items (such as TV seasons), use a compact vertical
    checklist (checkbox, label, status, and inline expand for details/episodes) rather
    than horizontal tabs that overflow on long lists.
- **Background jobs and live progress**:
  - Asynchronous host operations (bulk removals, title requests and their background
    searches) hand off immediately to a persistent `ToastCard` with an
    `IndeterminateBar` mounted in the application shell (`RemovalNotices`,
    `RequestNotices`), refreshing via SSE invalidation (`live.ts`) and short polling
    until settling into a dismissible outcome toast.

## Interaction states

- Cleanup review uses host-owned eligibility and durable scan receipts. Show the
  all-account viewing scope, snapshot freshness and date added to the media
  server; missing or stale evidence is never labelled unwatched. Default to
  eligible candidates, with All results explaining protected, viewed, unknown,
  unmatched and excluded titles. Exclusions are reversible review preferences.
  Label sizes as size on disk, the library's name for the same per-title total,
  and explain that hardlinks prevent a guaranteed reclaimed-space estimate; a
  second name read as a different, per-file measure. Keep connection setup in
  the shared
  provider editor and state that review makes no changes to media.
- Automatic **Search** addresses the selected episodes/movie items, whether they
  are missing or eligible for a quality-profile upgrade. Selection actions must
  not broaden an episode selection into a whole-series sweep. Wanted and detail
  pages share this meaning. A title with several items has its own, explicitly
  named **Search monitored** in its header: its monitored items, one
  search per section as Sonarr runs a series season by season, because a search
  settles on one release. This follows [Sonarr's selected cutoff-unmet search](https://github.com/Servarr/Wiki/blob/master/sonarr/wanted.md#cutoff-unmet)
  (verified 2026-09-25); the native whole-target upgrade API remains available.
  A title with exactly one item *is* that item, decided on item count,
  never media type: its header has Search and Search by hand for it and a
  *Monitored* toggle, and a *File* section replaces the list. It has no table,
  checkbox, monitoring preset or counts, there or on a Library card.
- **Search by hand** opens in a dialog, from a title, its chosen items or a
  download: its button follows the reader down a long list, so results placed in
  the page would land out of sight above it. It is a comparison: quality, languages, score, size,
  age and seeders each have a column that sorts the list, as in Sonarr's and
  Radarr's interactive search. Every Grab is a secondary button, since a column
  of primary ones points at nothing. It opens in the automatic search's own order,
  best first, and a third press on a header returns to it; what an indexer did
  not state sorts last either way. The verdict is one short state under the
  name (*Accepted*, *Not an upgrade*) with the host's sentence a fold away, and
  refused releases stay listed until hidden, because a person may overrule them.
  Below 80rem the columns become one line of facts under the name.
- **Wanted** has a row per title: what it wants counted as missing and as
  below the cutoff, or the item itself where there is one. Its items fold open by
  section. Each title and section is searched in one press, for the listed items
  only; several titles go through a review. Titles, not episodes, are selected:
  choosing episodes is the title page's work.
- **Import** reviews groups, not files: what needs a person first and open,
  then one folded line per title and season with its count, size and destination
  folder. A file is one row; its path, destination and match editor are its detail.
  Files nobody has a title for offer *Add this title* in place, and adding it loses
  nothing already settled (ADR-0047). A title of several files is one row, with their
  number and size and, in its detail, the files in order; loose files the host would
  not decide about are ticked within their group and matched as one.
- **Settings refuse a mistake where it is made**. A root folder is added only
  if the host can write in it, and the refusal says why; an optional field most people
  want set starts filled in on a new provider (ADR-0065 `suggested`) and says what
  needs it. Save waits, focusable, until something has changed. Reference material,
  such as the naming tokens, is listed once and on demand.
- **A list says what is unusual.** A poster card names monitoring only where a title
  is not monitored; *Organize files* lists only files
  that would move or cannot.
- **Unified intake on Discover** replaces the standalone `/add` page. Discovery
  cards, search results, and spotlight slides overlay live local library status
  for operators and Viewers via chunked batch resolution (Requesters never call
  library resolution). Opening a title shows **Open in Library** when held; for
  `library.manage` roles (Admins and Editors), unheld titles open a compact
  Seerr-style **Add** modal (`AddRequestModal`) pre-filled with **Default add
  destinations** (root folder, domain-filtered quality profile, movie minimum
  availability, or series numbering) — or an explicit prompt to configure
  defaults when unset — while already-held unmonitored titles add in one click
  even without defaults. Requesters stay defaults-required and library-free.
  The Command Palette (in the Manage shell) and **Import** retain the shared
  `add-form.tsx` modal; the palette's fallback search link opens
  `/discover?query=…`. Legacy `/add` addresses redirect (`replace`) to
  `/discover` for operators and return `404` for Requesters.
- A release name may break after its own separators, never inside a word that
  fits its box.
- The automatic-search status panel reports work in progress, not history.
  It shows active operations and those that finish while the page is open,
  including one started there that finishes before the page's first read;
  outcomes already finished on arrival, reload or navigation stay hidden. A
  watched success stays 4 s and a failure-type outcome 10 s (Sonarr's command
  messages, `commandActions.js`, verified 2026-09-26), each with Dismiss and
  its download links. Row states and outcomes are announced by a polite live
  region that stays mounted (visually hidden) even while the panel is absent,
  so the first row is spoken too; hover or focus on a row holds it and
  restarts the time on leaving.
  A hidden or dismissed row passes focus to the next row, the previous one or
  the nearest control beside the panel, never `<body>`. Rows appear and leave
  without motion. With nothing to report the panel takes no space: a first
  read is announced to assistive technology only, and a failed read is one
  muted line with Try again, because automatic Search waits for status.
  Last-known rows keep the full stale-status notice.
- Downloads opens on work in progress or needing attention (grabbed and
  failed); finished imports belong to History. The host filters by
  state set so the total and pages stay truthful. *Any* is an explicit URL
  choice, and an empty default view says nothing is downloading and links to
  History. This follows Sonarr, whose queue drops a download once imported
  (`DownloadMonitoringService.DownloadIsTrackable`, verified 2026-10-11).
- Refused releases on a download are summarised by the host's category
  ("38 not an upgrade · 4 blocklisted"), most common first, with the
  next step beside the summary: **Search by hand** for the same items, where
  any refused release can still be grabbed, and a link to the setting behind
  the most common refusal (quality profiles, quality sizes or the title's
  blocklist). The full list with each reason stays behind **Show every
  refused release**. Never group by the reason's words (ADR-0022 amendment).
- Monitoring toggles keep one name ("Monitor S01E01") and report state with
  `aria-pressed`; they never swap to the opposite verb. A row shows the state
  ("Monitored" / "Not monitored") beside the icon, not an action word.
- Interface copy says "titles", not "targets", and page descriptions state
  purpose or are omitted. Every sort a list offers orders the whole list on
  the host before paging; never offer a sort that reorders only the page in
  view. The Library offers exactly the sortable fields of the host's field
  catalog (ADR-0062 amendment), in its order and from the direction
  the catalog says the field is usually asked in.
- Library view options come from the same catalog. Each layout has one
  **Options** popover at the toolbar's trailing edge: the table shows, hides
  and reorders its columns after the always-first title; list rows and posters
  pick the facts under the title (year and monitoring are always drawn
  beside it); posters also pick Small, Medium or Large (`poster-card-*`
  tokens; below `sm` Small and Medium both draw two columns, since three
  overflow a 360px phone). Reordering has Up and Down buttons as the keyboard path, focus
  staying on the moved field, with drag as the pointer shortcut. A choice
  redraws at once and saves to the account, patching only that layout's keys;
  a refused save is undone and says why (the host's short reason, else "Not
  saved. Try again."). A link's `hidden` columns win for that visit without
  changing what is saved; Options always edit the saved columns, and choosing
  there drops the link's override. A session with no account has no Options.
- Fact lines (`A · B · C`) carry each separator in front of its fact inside a
  clipped gutter, so a wrapped line never starts or ends with a dot. Use the
  shared `FactLine` for them.
- List rows have one anatomy:
  selection box, identity (title, then release or item), a fact line, state,
  then actions. `DataTable` columns declare `role: 'selection'` or
  `role: 'actions'`; actions sit in `RowActions`, which stays on one line at
  the row's trailing edge on wide screens and on a phone follows the card's
  primary facts, before its details. Rows of a long list of short things use
  `role: 'controls'` instead (a title's items, below). A
  table whose columns cannot fit beside the sidebar (Downloads) becomes cards
  below 80rem (`ledgerBelow="wide"`) rather than scroll its actions past the
  panel edge. Do not repeat a fact the row already states (a movie's one item
  is its title) or give a column to what fits the fact line. Mark only the
  exception (Disabled, not Enabled on every row); leave out a fact nobody
  reported rather than print "Not reported" in its place; say advice shared by
  a group once. A cell holds facts, never a button: row actions
  live in `RowActions`, and a read that already polls gets no per-row refresh. Host messages
  longer than two lines use `LongText` (a two-line preview and a **Show full
  message** disclosure); text with no break opportunity may break anywhere so
  it never widens the table.
- Row actions have one pattern (UX walkthrough finding R04):
  a grid of labelled buttons repeated down every row was noise. The row's one
  frequent, safe action (Edit) stays visible, always through `RowActions`
  `primary`, whose accessible name names the row: icon and verb in comfortable
  density on a screen of 80rem or more; the icon alone (`Button shape="icon"`,
  36px, verb as tooltip) in compact density, below 80rem (where dense tables
  already compete with the sidebar for width) and in a phone card. The pencil
  is the same everywhere, so a touch reader learns it once; the verb stays the
  accessible name. Secondary and destructive actions go in an overflow (⋮)
  `MenuButton` named "More actions for <row>", each item with an icon and a
  label; destructive items read in the critical tone and open their named
  confirmation, and closing it returns focus to the trigger. The overflow
  lists only what the row can do now, with one exception: an action every
  row offers but this row cannot use yet may stay listed, disabled, when its
  item carries a description saying why ("Already the default"), so a
  reader learns where it lives instead of finding it missing. A lone
  destructive secondary (Remove,
  Delete) still goes there, which keeps it off the primary path. A row whose
  only action is a secondary one (Forget) keeps it as a labelled button, since an
  overflow holding everything hides the only thing to do. A write's result is shown by the page, named
  by title, not inside the row: an imported or removed entry leaves the list,
  and focus then moves to the same row's actions, the next row, the previous
  one, or the region's first control.
  Primary per page: Downloads shows the next step its state asks for (Import
  a grabbed transfer, Retry a failed one; a finished download the host cannot
  read or place is *Import waiting*, tried again by itself and by *Try the import
  again*, with the reason, and a link to the download client's settings when the host
  cannot see the files;
  an imported entry has none, and a
  failed search with refused releases offers Search by hand in its overflow,
  never as a button in the Detail cell);
  quality profiles, tags and providers show Edit/Rename, the reason a person
  opens those lists; users show Reset password, the routine visit.
- Quality sizes are one row per quality: the name, a three-thumb
  `RangeSlider` (minimum, preferred, maximum) across the remaining
  width, then the ⋮ menu; below 48rem the
  slider takes its own full-width line under the name. A table of `min–max`
  text and a dialog per row made a routine tweak five steps. The track is thin
  and quiet (border-strong, accent between the thumbs, 16px dots in 24px hit
  areas); each end is read out above it, minimum left and maximum right, in
  MB/min and ≈ GB per hour (MB/min × 60 ÷ 1024), "No minimum" at 0 and "No
  limit" at the top. The preferred size is a ring thumb between them, read out
  in the middle ("Preferred 95 MB/min"); at the top of the track it is
  "Prefer largest", as the maximum's top is no limit. It never refuses a
  release, only ranks otherwise equal ones (ADR-0048). The scale is a square root over
  0–1000 MB/min, so the
  small sizes most qualities use get most of the track. Sonarr and Radarr use
  `x^(1/1.1)` over 0–1000 and 0–2000 (`QualityDefinition.js`, verified
  2026-10-18); the square root is the maintainer's choice. The ends stop at
  each other rather than cross; an end moved onto the preference pushes it
  along, and the preference stops at the ends. The maximum or preference
  moved to the top is no limit or "prefer largest" even where a stored value
  lies above the track. **Enter exact values…** has a third, optional
  *Preferred* field (empty prefers the largest) that must lie in the range,
  and resets cover the preference too. The ring is drawn above the minimum's
  dot, so a pointer takes the ring where they meet. Where "prefer largest"
  sits on the maximum, the ring widens into a halo below the maximum's dot: a
  pointer on the dot takes the maximum and lowers it directly, the ring riding
  along and the preference staying "prefer largest"; the halo is its
  own 32px ring drawn under every dot, so a pointer on the ring showing past
  the dot takes the preference, and a press on the track there grabs it
  rather than moving the maximum. That 4px ring is under the touch
  target size; the keyboard and **Enter exact values…** set it too. A
  preference a compat client stored outside
  the range is brought inside it by any edit of the row. Edits are
  held until one **Save changes** sends them in one write; that sticky bar,
  with its count and **Discard changes**, is the only sign of unsaved edits,
  and an edit equal to what the host answers holds nothing. Sliders and menus
  wait while a save or reset is out. A **Changed** tag beside the name marks
  a row whose stored limits differ from the captured default the host
  reports; a row stored at the default (as a full Recyclarr sync leaves most)
  is not changed. There is no state column. The ⋮ menu offers **Enter exact
  values…** (held like a slider edit) and **Reset to default**. On a stored
  row the reset reads in the critical tone and asks first, naming the default
  it returns to ("Reset WEBDL-1080p to up to 100 MB/min?"), then forgets the
  stored row; on a row only held it drops the edit; on a row neither stored
  nor held it stays listed, disabled, with "Already the default" (the row
  actions exception above). The reset asks like every destructive
  confirmation (below); a failed one is reported on its row and keeps the
  held edit.
  **Reset all to defaults** sits
  in the panel header, disabled while nothing is stored; it asks first in the
  same tone, forgets every stored row in one write and drops held edits.
  Leaving the page, by a link or by closing the tab, with held edits asks
  "Leave without saving N changes?" (**Stay on this page** focused,
  **Leave without saving** critical). A leave asked for while a save is out
  waits for its answer instead, in a "Saving your changes" dialog whose
  **Stay on this page** calls the leave off: a save that lands lets it
  through, and a failed one asks as above, its failure on the save bar. Browser Back is
  asked about the same way; the address bar already
  shows the destination while the dialog is open, as the router learns of
  Back after the browser moved, and Stay puts it back. A refetch that shows the
  host already holds every held edit lets an asked leave through: nothing
  would be lost, and the person asked to leave. A thumb being dragged re-renders only its
  own row; the page holds the range once the thumb comes to rest, and a test
  counts slider renders to keep it so.
- Form submits sit on the row they complete: joined to a lone field, or after
  the last field's own action.
- Setup gaps are stated before they fail: the Library lists missing required
  setup, and a page that needs it shows a setup state in place of the control.
- System health problems give each failing provider kind one row ("3 indexers
  failing") with its worst status; a **Details** disclosure, named after each
  provider, opens to every instance's message, guidance and fix link. A lone
  failure keeps its own row, and stale or unchecked providers are not failures,
  so they stay apart. Rows are grouped by the host's check `kind`, never by
  message text, and the summary counts distinct problems. The grouping follows
  Sonarr's [`IndexerStatusCheck`](https://github.com/Sonarr/Sonarr/blob/develop/src/NzbDrone.Core/HealthCheck/Checks/IndexerStatusCheck.cs)
  and `DownloadClientStatusCheck`, which report every failing instance of a
  kind in one result (verified 2026-10-11). The status differs on
  purpose: Solarr shows the worst member's, where Sonarr reports an error only
  when every enabled instance fails and a warning otherwise.
- Pages remember how they were last arranged (ADR-0068): the Library's
  layout, sort and filters, the calendar's view and filters, the Downloads and
  History filter, Wanted's and Cleanup's choices, saved per account as the
  reader changes them, with no settings form and no "make default" step:
  a choice is made where its effect is visible. A link that states a choice
  wins and saves nothing; a link that asks its own question (a filter, search
  text, a tag or one title) is not narrowed by remembered filters. Theme and
  density are on Preferences, in an Appearance panel that applies at once and
  stays per browser, as the sidebar fold does; the sidebar is navigation only,
  so its height goes to the sections. The sign-in frame keeps its own
  appearance controls.
- A paged list's rows per page (10–200) are chosen in a selector beside its
  page control and remembered per list. The selector stays when one
  page holds everything, so a large size can be undone. The start page (the
  Library unless chosen) is on Preferences; the brand link leads to it.
- The Calendar's agenda length (7, 14 or 30 days) is chosen beside its view
  and remembered; the first day of the week is on Preferences,
  the language's own until chosen.
- Dates and times follow the reader's styles on Preferences: every
  date goes through the shared formatter. Pass `relative: true` only for a
  date standing alone (a cell, a heading), never one inside a sentence.
- The wide sidebar folds to a 4.5rem icon rail (per-browser choice). Folded nav
  links keep their label as the accessible name and show it as a tooltip.
  Search stays in the top bar either way. The phone drawer ignores the choice.
- Modal and drawer backdrops use the `scrim` token, set per theme. Never derive
  a backdrop from `fg`: in the dark theme that brightens the page.
- Icon-only buttons use `Button shape="icon"` (a 36px square) with an
  `aria-label`. Classes are not merged, so padding overrides do not work.
  Button labels wrap only between words.

- Filter toolbars follow the Sonarr/Radarr baseline: one bar above the list,
  questions on the leading edge and presentation on the trailing edge. Row one
  holds search and facet selects, aligned on their control edge. Row two holds
  on/off refinements as chips (checkbox semantics) at the start; occasional ones
  (Library's files, tags and numbering review) are a select or button there instead. Order, layout
  and column controls go at the end of that row. Without chips, they share row one;
  a lone toggle may also join row one beside its facet.
  A facet away from its "any" value draws in the accent, so active filters
  scan without reading every control. A list the reader grows, such as tags, is
  never a chip each: it opens from one button that names what is chosen, so the
  bar keeps its height however long the list. Segmented controls in a toolbar may hide
  their caption visually when the options name the choice; the group name stays.
  Below 48rem, a toolbar may keep search visible and fold its facets, chips
  and view controls behind one **Filters** toggle that shows the active count
  in its name, so the first result is on screen without scrolling. The toggle
  stands above what it opens, so it stays under the finger.
- Selected rows are tinted with the accent surface in list, table, ledger and
  poster views, alongside the checked box.
- Field, column and group labels are sentence case. Counts and totals use
  tabular numerals in the interface face; monospace is for paths, measured
  values and the user-facing slugs a person types or picks (profile, format,
  root-folder and provider keys), never for the host's internal ids.
- Things are named by title. Every result, confirmation, accessible name and
  host refusal names the show, movie, episode or release (`Babylon 5 — S01E01`,
  the release title), never a target or item key (`series:v1:…`), a uuid or an
  acquisition number. Those ids appear only inside a technical-details
  disclosure or on a diagnostic page such as Parse, marked
  `data-identifiers="allowed"`; the frontend suite and `ui_verify.py
  --check identifiers` fail on any other visible or announced one. Outcome
  types carry the label from data the page already holds, so naming a thing
  never costs a fetch.
- An item with a name of its own shows it after its label (`S01E02 · Half Loop`),
  on its own row and wherever one item is named beside its title.
  Accessible names of its controls keep the label alone, so they stay short.
  Several items are named as the host shortens them (`describe_items`): a whole
  section by its heading, three or more in a row by first and last
  (`S04E02–S04E05`), never as a list of a season's numbers.
- Empty states inside a panel are a dashed, unfilled placeholder, not a second
  filled box. Pending and error states keep their status surface.
- Dialog forms end with the shared `ModalFooter`: the last element of the
  dialog content, sticky to the bottom of the scrolling body. It sits in flow,
  so the last field scrolls clear above it. Save/test status renders inside the
  footer above the buttons, keeping the result of an action in view.
  A form's actions start at its leading edge, the one that saves first, in a dialog and
  on a page alike. A confirmation that asks one question keeps its two at the end.
- Dialogs (`ModalDialog`, `ConfirmAction`) rise from the foot of the screen on a phone, as
  sheets do, and are centred from 40rem up. `BottomSheet` is for narrow screens only; wider
  ones show its content in the page or a side panel. Both are placed in the visible part of
  the screen, by React Aria's `--visual-viewport-height` (`visibleAreaClass`), never by `dvh`
  or the screen's own bottom edge, which a phone's toolbar and keyboard can cover.
  By touch, both are pulled down to close from anywhere that is not scrolled down, under a
  handle (`SheetHandle`); pushed back before letting go, they stay. A pull is a dismissal:
  it never confirms.
- Loading: retain route chrome, section identity, and announced pending state.
  One loading language (UX walkthrough finding R12):
  a page read draws a skeleton of the content it waits for (`ReadState`
  `pending="rows" | "posters" | "header"`, or `PendingSkeleton`); work with no
  content shape uses `PendingState`, a sentence with a sweeping indeterminate
  bar. While a navigation resolves its route or a page's first reads, a thin
  bar runs along the top edge (`RouteProgress`), staying 200 ms past the last
  read so dependent reads keep one bar. It counts only reads a mounted page
  waits on: refreshes of data already on screen, hover prefetches, and searches
  the person started (`meta: { routeProgress: false }`, which show their own
  pending state) never start it. While the session resolves, the logo splash
  covers the frame; its mark is the decorative `SolarrMark` beside the
  "Opening Solarr…" text. The page stays mounted beneath it, hidden and
  `inert`, so its reads run beside the session read; a reader then refused is
  sent to sign in and those reads are discarded.
  Every loader is drawn only after `LOADER_DELAY_MS` (200 ms), so a read that
  answers at once flashes nothing, while its `role="status"` text is present
  from the first render. A write's pending state (`WriteState`) is drawn at
  once: the person who pressed the control is waiting for it. Under reduced motion skeletons stand still and no bar
  is drawn. No loader shows a fixed partial bar: it claims a progress nobody
  measured.
- Empty: explain the absence and name the next useful action when one exists.
- Error: retain page context, state what failed, and offer a precise retry or correction.
- Success: use the same action vocabulary in controls, result text, and receipts.
- Long selectable lists place selection actions before the rows. With nothing
  selected, show only a compact unboxed hint; do not reserve a large empty toolbar.
  Once selected, the sticky toolbar keeps the count, clear action and available
  bulk actions below the shell header while the list scrolls. Expand and fade
  the controls over 200 ms; disable the transition for reduced motion. Preserve keyboard
  focus when selection changes, and the reader's place in the list when it clears:
  nothing scrolls the page. A selection clears once its work has started, so the next
  one can be made at once; a title whose work was refused stays selected, ready to be
  tried again. Titles being removed say so, are dimmed and cannot be selected.
  A removal runs on the host, so its progress and receipt follow the reader across
  pages and reloads (`RemovalNotices`). Any other bulk action's float in the toast
  stack (`WriteState` `floating`), because the toolbar is far from any fixed place in the
  list and goes away with the selection. A clean receipt passes after five seconds; one
  that names a failure stays until dismissed and scrolls when long.
- Say what a write did where the person can see it from the control they pressed:
  a row's or title's action floats all of it, since the row may be gone by then; a
  settings save floats its progress and *Saved*, and keeps a refusal beside the form
  (`errorInPlace`); a dialog keeps its own in its footer; and a result that was asked
  for (a test, a preview, an import report) stays in the page. A clean
  answer never moves the page under the person who pressed.
- While a Library selection exists, a click anywhere on a poster card, list row
  or table row (phone cards included) toggles it instead of opening the title
  (UX walkthrough finding R09):
  one missed corner box used to leave the page and lose the selection. The
  poster art stops being a link; the written title stays a real link. Shift-click
  sets every title from the last toggled one to the clicked one, in the order
  on screen, to the clicked title's new state; selecting the whole page or
  clearing leaves no title to range from. A modifier-click on the art toggles
  too while selecting: opening in a new tab stays on the title link. A click
  that ends a text selection does not toggle. The rows show the pointer
  cursor (box included), do not select text, and the selection toolbar says
  "Click titles to add or remove them"; clearing the selection restores
  navigation. Keyboard focus stays on the existing stops, no tab stop per
  card: on a title's box Space toggles and an unmodified Enter opens the
  title, and each box's description says so. Parity: Radarr's select mode covers the poster with
  its toggle (`MovieIndexPosterSelect`, full-size `.checkButton`), and both
  Sonarr and Radarr range on Shift from `lastToggled` (`toggleSelected`);
  Sonarr's own poster toggle is only the 36px corner. Only the Library rows
  take clicks: `DataTable`'s `onRowClick` is opt-in, so Wanted, Blocklist and
  Downloads selections keep their box-only rows.
- A title's items are a list of short rows: one line each with the
  label and name, date, file state, and Monitor and Search as icon buttons
  (`DataTable` `role: 'controls'`, which keeps them on the line on a phone too,
  where date and file state sit under the name). What is wanted, audio and
  video, release, path and **Remove file** open under the row (`rowDetail`);
  the destructive act is never the row's loudest control. File state is one of
  quality and size, *Missing*, *Not out yet* or *No file*; *Not monitored* and
  a download in progress are added, *Monitored* is not. An episode
  also shows its still and two lines of its description (on a phone under the line,
  with the date and file beside the still);
  a press anywhere on the row, not only its chevron, opens the whole description and the
  file facts (`rowDetail.opensOnPress`). Sections run newest
  first, as Sonarr lists seasons, and all start folded, as on a request page; each header carries its files, size, downloads in progress and
  what is not out yet. A search within one section reports under that header
  (`SearchOperationStatus` `isInline`), folded or not, and others above the list.
  *Missing* means the same on the title, its sections, the Library and Wanted:
  out by the host's date, monitored, and without a file.
- One frame at most. A title's page, in the library and for a request, has flat panels
  (`Panel` `isFlat`): below 48rem they lose their frame and a line sets them apart. What is
  in them has none at any width: settings stand free, a folding section has a line above
  it (`Disclosure` `isFlat`), and facts are label and value on plain lines, not bordered
  chips. Phone rows run to the screen's edges with a line between (`DataTable` `isFlat`),
  not each in a card. The narrow `--spacing-panel` is set once in `tokens.css`.
- Media-detail monitoring presets are immediate actions, with pending, success and
  error feedback beside the controls. Keep them repeatable after individual-item
  edits or failures. Derive the active preset from the persisted title and all
  item flags; show Custom for mixed flags. Hide Missing existing items when the
  complete current catalog has no files, because it then duplicates All existing
  items (including an empty catalog). Use All for that state; no browser preference
  is needed. Keep Missing when it has a distinct effect on existing-file items.
  Offer Future episodes only where the host names a title's future items. When
  two presets describe the same flags, show the one just applied, else the first
  of All, None, Missing, Future.
- Background activity (ADR-0063) has two surfaces. The top bar's
  activity button shows the running-search count and opens a panel with what
  is running and the recent events, each named by title and linked to its title
  or download. Toasts stack at the foot of the viewport: events within 1.5 s
  batch into one toast per kind and title, one polite status region each.
  Routine toasts pass after five seconds; a failure stays until dismissed and
  cannot be muted. A toast says what happened and where to look, never why: a
  failure's reason (the host's text) stays on the Downloads row the toast
  links to, and in History. Searches are never toasted, and on Downloads neither are
  grabs and imports. Never toast history from before the page loaded. Past
  three failures they collapse into one summary linking to failed downloads;
  with more than one toast, offer Dismiss all. Every toast, receipts included,
  shares the one stack.
- Monitoring success uses a non-blocking toast that dismisses after five seconds,
  pauses while hovered/focused and can be dismissed manually. Keep the current
  state visible in the control; retain inline pending/error feedback. Omit both
  explanatory and current-state paragraphs; show a short Custom label only for
  mixed states without a selected preset.
- Shared buttons expose controlled `isSelected` for persistent selection:
  accent surface, accent border and checkmark, with `aria-pressed`. This is
  separate from the transient pressed interaction and stays visible while saving.
  Failed saves retain the last confirmed selection; ordinary buttons remain unchanged.
- A Requester's title page puts the art first, then the name, the request and the facts,
  then what the source knows more of: seasons, release dates, or a recording's edition,
  each only where there is something to show. Below those, on-demand horizontal scroll
  shelves (`HorizontalStripPanel`) keep the page height bounded while letting readers
  explore cast and crew, franchise or book-series entries (with the current title marked
  `aria-current="page"`), and recommendations or similar titles, followed by a flat
  details list with validated external links. Cast, crew, authors and narrators link to
  dedicated person pages (`/discover/people/{namespace}/{value}`) inside `RequestsShell`,
  showing a host-proxied portrait (omitted when absent), collapsible biography, external
  links, and a wrapping credits grid (`posterGridClass`). Looking at a season and choosing it are two
  things: a box beside its name puts it in the request, and **Episodes** unfolds what is in
  it. Every season starts folded, since one season's episodes are several screens on a
  phone, and is read when unfolded. An episode shows its still where the source has one,
  served by the host (ADR-0038); its season's other rows keep the room. On a phone the chosen
  seasons are requested from a bar at the foot of the screen, clear of the last row and of
  toasts. What cannot be requested says so where the button would be.
- Discover and search results read ahead what the inspector shows (`useTitlePrefetch`): the
  titles the reader stopped at, two at a time, and at once the one pointed at, focused or
  touched. Nothing is read of what scrolls by, and a failure ends it for that list.
- A trailer loads nothing from another site until *Play trailer* is pressed (ADR-0038).
- A title page opens with what tells the title apart and how it stands (amending the
  earlier rule that kept occasional actions visible): name with
  year; a line of kind, network or studio, status, runtime, rating, genres and
  IMDb; a line of files, missing, size and the next or latest date; two lines of
  overview. Searching it is top right. Organize files, Refresh and Remove sit in
  the ⋯ menu beside it, removal last with its named confirmation, because they
  are the rarest things done there. An unresolved organization keeps a visible
  button naming its state, so trouble is found without opening the menu.
  Monitoring, profile, availability, numbering and tags share one row; path, added, ids,
  alternative titles and scene numbering are under *Details*. A zero runtime,
  score or vote count is a provider's unknown and is left out, never shown as 0.
- Destructive confirmations: every action that removes, forgets,
  unblocks or replaces what a person set (a title or file, a user, tag, root
  folder, provider, format, profile, queue or blocklist entry, a stored size,
  the API key) asks through `ConfirmAction`, whose `tone="critical"` every
  call site states. The confirming button reads in the critical tone
  (`Button variant="critical"`), never the accent, and the dialog opens with
  Cancel focused, so Enter right away changes nothing. The Block dialog
  (ADR-0046) keeps its own two actions and opens on Cancel too; once its
  removal option is ticked, **Block** reads in the critical tone.
- Pending writes: the control a person pressed, or typed Enter in,
  keeps focus while its write is out. A button that starts a write, including
  a `ConfirmAction` trigger focus returns to, is `isPending` (React Aria keeps
  it focusable, refuses presses and announces the wait), not `isDisabled`. A
  text field in a submitting form is `isReadOnly`, and the form's submit
  handler ignores a second submit while the first is out. A choice whose
  change writes, or that sits in a submitting form, waits the same way: a `Select` is
  `isPending`, a `RadioGroup` `isPending` (read-only,
  not faded: its muted options at 75% fell below text contrast).
  Switches and secondary buttons nobody is on may still wait disabled. A
  button that becomes disabled while it holds focus (Save with nothing left
  to save, Search once its search runs) stays focusable as `aria-disabled`,
  refusing presses, until focus leaves it (`ui/button.tsx`).
- A save refused at a field (a name already taken, a provider's missing
  value) moves focus to the first field marked invalid, so the reason is heard
  where it is fixed rather than left on the submit (providers, formats,
  profiles). A refusal said as an alert rather than on a field (a
  profile's missing cutoff) leaves focus where it was.
- Disabled: retain a readable reason or surrounding context; never rely on opacity alone.
- Offline/slow network: keep the shell and current route visible; polling remains the
  fallback when live invalidation is unavailable.

- A host credential shown to a person (the API key, Settings → General,
  ADR-0066) is masked until **Show key** and copied by **Copy key** without
  being shown, so a shared screen does not give it away; a copy that fails
  says to show it and copy by hand. Replacing it asks first and says who loses
  access (every connected app). A value the environment sets is shown with
  where it comes from and offers no replace.
- A host with no account sends every page to **Create administrator**, which
  asks first for the one-time setup code from the host's log, its help saying
  where to find it, and says a wrong code on that field (ADR-0066); losing the
  race to another holder of the code says an account exists and moves on to
  signing in.

## Content voice

- Tone: direct, operational, and conversational without cheerleading.
- Terminology: use the person-facing words in the message catalog; host-owned values are
  quoted faithfully.
- One form per thing, on every page: a quality by its definition's name
  (`useQualityName`), never its id; a *download*, not an acquisition; a language by
  name (`languageLabel` for a release's word, `trackLanguage` for a file's code);
  consecutive episodes as a range and a whole section as its name; a release name that
  breaks after its separators (`ReleaseName`). The host counts in words with `counted`,
  never "item(s)", and says *nothing was due* rather than "0 of 0". One icon means one
  destination.
- Microcopy rules: sentence case, active verbs, one job per label, explicit destructive
  consequences, and no filler headings or repeated page titles.

## Implementation constraints

- Framework/styling system: React 19, TanStack Start/Router/Query, Tailwind CSS v4
  semantic utilities, React Aria wrappers, and Lingui catalogs.
- Design-token constraints: feature code uses semantic utilities only; no raw palette,
  type-scale, radius, shadow, or ad-hoc breakpoint system.
- Performance constraints: keep pages bounded, do not fetch extra data for presentation,
  and do not render duplicate interactive trees solely for CSS layout.
- Compatibility constraints: native API data remains truthful; alternate titles and
  identifiers may remain stored for matching/compatibility even when omitted from the
  primary media-page presentation.
- Test/screenshot expectations: targeted component tests plus browser checks at the
  supported viewport matrix, light/dark/high-contrast themes, compact density, and the
  `en-XA` pseudo-locale. Assert document overflow and narrow-row action reachability.

## Open questions

- [x] Mobile shell search collapses behind a search icon in the top bar, which opens
  the field focused (maintainer, 2026-10-11; see Information architecture).
- [ ] Re-evaluate which provider provenance fields deserve a dedicated diagnostics view
  once system/health pages exist; owner: Phase 4 design; impact: media-detail density.
