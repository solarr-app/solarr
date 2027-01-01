# ADR-0068: Remembered page views

Status: accepted (2026-10-24). Extends [ADR-0062](0062-per-account-interface-preferences.md) and
replaces its explicit Library default layout (the *Make default* prompt and the
layout choice on Preferences).

## Problem

Every page except the Library's layout opened on a built-in arrangement: the
calendar on its agenda, the Library sorted by title, Downloads on unfinished
work. A reader who preferred the month view or the largest titles first chose
it again on every visit. The Library's layout could be saved, but only as an
explicit default, through a prompt or on Preferences.

The maintainer decided (2026-10-24) that arrangement and filters are
**remembered from use**, not chosen on a settings page: "to have a nice
layout/combination set and you have to go to another page where you can not
see it live and you need to remember the combination you liked" is both
unintuitive and annoying. Sonarr works this way: each page's options store
(`createOptionsStore`, e.g. `Calendar/calendarOptionsStore.ts`,
`Activity/Queue/queueOptionsStore.ts`; checked 2026-10-24) persists its view,
sort, selected filter and page size as the reader changes them, in browser
storage. ADR-0062 already placed such choices on the account instead, so they
follow a person between devices.

## Decision

### What each page remembers

| Page | Remembered | Not remembered |
| --- | --- | --- |
| Library | layout, sort, direction; kind, monitored, missing only, cutoff unmet | search text, tags, `hidden` columns |
| Calendar | view (agenda, week, month); kind, monitored | the anchor day |
| Downloads | state | target, page |
| History | event | target, page |
| Wanted | kind, missing only or below the cutoff | page |
| Cleanup | preset, status, sort, direction | page |

Search text, the page number, the calendar's day and a title narrowing are
the question of the moment. Tags are left out because a deleted tag would
leave a remembered filter matching nothing. A link's `hidden` columns are
already a per-visit override of saved view options (ADR-0062).

### Saved when the reader changes the page

A change made on the page saves the remembered values **it touched**, each
equal to its built-in default saved as `null` (cleared), so clearing a filter
is remembered as "no filter". Values the page drew from a link, the page
number and the search text are never saved: arriving by a link, Back or a
reload and then paging or searching leaves what is remembered alone, so a
link's one-off question never replaces the reader's arrangement. (A snapshot
of the whole drawn view was the first design; its review showed that
paging after a link saved the link's filters.) The write is a merge patch of
those keys only (ADR-0062).

The session's copy changes before the page navigates. A filter cleared to its
built-in default leaves the URL silent, so the page would otherwise read the
old remembered value back while the save waits behind an earlier one in the
preferences queue. A refused save rereads the session, which corrects the
page; a successful one answers the whole document and needs no reread.

### Applied where the URL is silent

The URL still wins, so shared links mean what they say. When a page resolves
its URL state:

- an **arrangement** value (layout, sort, direction, calendar view) the URL
  does not state takes the remembered value, else the built-in default;
- **filters** take the remembered values only when the URL asks no question of
  its own: none of that page's filters, and no search text, tag or title
  (`target`). A link asking one question ("missing only", "this title's
  downloads") is not silently narrowed further by a remembered filter.

The page then draws the resolved values, and a change writes them all to the
URL (resolved from the current URL, so two changes before a redraw both
stand). A filter filled from memory therefore does not vanish when another
one is changed, and a link copied after any change reproduces the view.

Resolution runs in each route's component, from the session the root gate
has already read, not as a redirect in `beforeLoad`: `beforeLoad` does not run
for the first match the client hydrates from its prerendered shell, so a fresh
tab would have opened on the built-in view. Validated URL state keeps a
remembered key absent (`undefined`) rather than filling the built-in default,
so "the link said title" and "the link said nothing" stay distinct. Links
between pages state only the question they ask.

### Stored in the account's document

The document stays `version: 1`, with a new optional top-level `pages`
section; every key may be absent or `null` (not remembered):

```json
{"version": 1,
 "library": {"default_layout": "table"},
 "pages": {
   "library": {"sort": "size", "descending": true, "kind": "movie",
               "monitored": null, "missing_only": true, "cutoff_unmet": null},
   "calendar": {"view": "month", "kind": null, "monitored": true},
   "queue": {"state": "any"},
   "history": {"event": "imported"},
   "wanted": {"kind": null, "missing_only": true},
   "cleanup": {"preset": "movies", "status": "all", "sort": "size",
               "direction": "desc"}}}
```

`library.default_layout` keeps its key and values and now holds the
remembered layout, so a default saved before this change keeps opening that
layout. The host validates what it knows exactly (layouts, Library field ids
as sorts, calendar views, cleanup presets, statuses and sorts, booleans).
Media kinds, acquisition states and history events are host words that
plugins and later versions extend, so they are validated as a short word
(`^[a-z][a-z0-9_-]{0,31}$`). A remembered value the client cannot draw
appears the way an unknown value in a link does.

## Alternatives

- **Explicit defaults on Preferences**, with a *Make default* offer on each
  page (the ADR-0062 model, extended): rejected by the maintainer. The
  arrangement cannot be seen while it is chosen, and every change takes a
  second step.
- **Browser storage**, as Sonarr does: rejected in ADR-0062; a choice made on
  the laptop would not apply on the phone.
- **Redirect bare URLs to the remembered state** in `beforeLoad`: it does not
  run for the prerendered first match (above), and each visit would add a
  history replacement.
- **Remember every visit**, links included: following "the missing movies"
  link once would have changed how the Library opens from the sidebar.
- **Per-key fill for filters too:** a link naming one filter would be
  narrowed by an unrelated remembered one, with no sign of why.

## Consequences

- Each change of a remembered value costs one small PATCH, serialized with the
  account's other preference writes (ADR-0062's one mutation scope).
- A bare link (`/library`) opens each reader's own view. A link meant to show
  one arrangement must state it, which a link copied after any change does.
- The Library's default-layout prompt, its per-tab "already offered" memory
  and the layout choice on Preferences are removed. Preferences keeps the
  choices that are not a page's arrangement.
- The Library's scroll memory is keyed by the resolved view, remembered
  values included.
- The in-memory Activity tab memory stays for the target and page
  within a session; remembered filters now also survive a reload.

## Amendment (2026-10-24): rows per page and the start page

**Rows per page.** Downloads, History, Blocklist, Wanted and Cleanup offer
10, 25, 50, 100 or 200 rows per page (the host caps every list read at 200),
chosen in a selector beside the page control as Sonarr's table options offer
`pageSize`. The choice is remembered per list as `pages.<page>.page_size`
(Blocklist gains a `pages.blocklist` section for it) under the rules above:
choosing saves only that key and returns to page one. A chosen size holds on
every screen; with none, a phone keeps its narrow 12-row page and a wider
screen 50. The size is not URL state: it is how the reader reads, not the
question a link asks, as the Library's view options are (ADR-0062). The
selector stays reachable on a single page so a large size can be undone, and
is hidden only when the smallest size holds every row.

**Start page.** `shell.start_page` (`library`, `wanted`, `calendar` or
`queue`; null is the Library) is chosen on Preferences, since it is not any
page's arrangement. `/`, signing in without a return path, and the brand link
open it; the brand links to it directly rather than through `/`.

## Amendment (2026-10-24): the agenda's length and the first weekday

**Agenda length** (7, 14 or 30 days; built-in 14) is an arrangement, so it is
chosen on the Calendar beside the view, not on Preferences, and follows the
rules above: URL state (`days`) when a link states it, else
`pages.calendar.days`, else 14. It changes the window the host is asked for,
so a link copied after choosing it carries it; moving moves by that many days.
Week and month grids ignore it, and their links leave it out. A link from
before views (`start=`) still opens that day's two-week agenda.

**First day of the week** (`display.first_day_of_week`, 1 = Monday through
7 = Sunday; null is the language's own week, as before) is a display choice
across every page, as Sonarr's `firstDayOfWeek` is, so it lives on
Preferences. The week and month grids and their anchors follow it. The route
validator no longer normalises the anchor, since it cannot read the session;
the route component and loader resolve it against the reader's week. JSON
`true` is refused rather than read as 1.

## Amendment (2026-10-24): date and time display

How dates and times are written is a display choice for every page, as
Sonarr's Settings → UI dates are, so it lives on Preferences beside the first
weekday, in `display`: `date_style` (`short`, `medium` or `long`) for a plain
date, `long_date_style` (`long` or `full`) for a spelled-out one, such as a
day's heading, `hour_cycle` (`h12` or `h23`), and `relative_dates`. Null is
the language's own, and relative dates are on until turned off. Each choice
is an `Intl` style rather than a pattern string (Sonarr's `MMM D YYYY`), so
every language keeps its own order and words.

The choices are applied in the one formatter every page writes dates with,
not at each call. A call asks for a plain or spelled-out date and gets the
reader's style of that kind, and the clock applies to every time. Only a date
that stands alone (a cell or a heading) may read "Today", "Yesterday" or
"Tomorrow"; a date inside a sentence never does, since the word would not fit
its grammar. Each option on Preferences is today written in that style, and
an example below applies the saved choices as soon as one changes. A chosen
clock writes a time by its parts, since a 24-hour language's short pattern
keeps a two-digit hour on a 12-hour clock ("03:04 PM"). Every date redraws at
local midnight, so an open tab does not keep "Today" into the next day.

## Amendment (2026-12-02): what Add was last used with

`pages.add.kinds` keeps, per media kind, the root folder, profile, monitoring
choice, minimum availability and *Search now* of the reader's last add, saved by
the add itself. It is the one page memory whose values are host keys and paths,
so a folder or profile removed since is ignored rather than refused. A reader
who has not added that kind starts from where the title of that kind added last
is filed, never from the first folder in the list: that filed series under films.

## Amendment (2027-01-01): explicit `library` start page and automatic `/` landing

`shell.start_page` now accepts `"discover"`, `"library"`, `"wanted"`,
`"calendar"`, `"queue"`, or `null` (**Automatic**):

- Choosing **Library** in Preferences writes `"library"` explicitly instead of
  clearing the key to `null`, so accounts that pick Library keep landing there
  after setup finishes.
- Choosing **Automatic** writes `null`: visiting `/` refreshes the session to
  read `setup_complete` and opens **Discover** (`/discover`) once local setup
  is complete, or **Library** (`/library`) before setup finishes. Requesters
  always land on `/discover`.
- The operator shell's brand link and Manage switch (`StartLink` with
  `operatorOnly`) stay inside the Manage surface, resolving `'discover'`
  (whether derived from `null` once setup is complete or explicitly set to
  `"discover"`) to `/library`.
- Legacy `/requests?tab=discover` links and `/requests` links carrying
  discovery query parameters (`kind`, `query`, `feed`, `hideAvailable`)
  redirect to `/discover`. Bare `/requests` opens the requests list.
