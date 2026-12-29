# Requester role: design

Status: awaiting approval. Issue: [#106](https://github.com/solarr-app/solarr/issues/106).

## Intent

A household member signs in, asks for a movie, a series or an audiobook, and follows what
became of it. Today that takes the admin, or a separate request app with its own metadata
and its own copy of the library's state. The admin wants neither another service to run nor
anybody seeing titles they keep private.

**Goals**

- Requesting is direct: what is asked for is added and searched for at once.
- A Requester learns nothing about the library beyond their own requests, and can change
  nothing but by requesting.
- The admin decides, per person, which media types may be requested and how many a week,
  and sees plainly what the role shows and hides.

**Not in this work, each a possible follow-up:** approval before a search, signing in with
Jellyfin, "Already available" in search, trending pages, a message when something is ready,
cancelling a request, a folder or quality profile per person.

**It has failed if** a Requester can find out, other than by requesting it, that the library
holds a title; or if one request downloads more than was asked for.

## What a Requester sees

The menu has **Requests** (the start page) and **Calendar**.

    ┌ Solarr ─────────────── Requests · Calendar ─┐
    │ [ Movies | TV | Audiobooks ] [ Search…    ] │
    │ 3 of 5 movies left this week                │
    │                                             │
    │ Dune: Part Two            Available         │
    │ Severance · Season 2      Downloading       │
    │ Some Film (2027)          Not found yet     │
    └─────────────────────────────────────────────┘

| Area | Shown | Not shown |
| --- | --- | --- |
| Requests | Their own requests and each one's status | Other people's requests or names |
| Search | Titles of the media types they may request | Whether you have a title; quality and folder choices |
| A title | Poster, year, description, genres, length, rating; author and narrator; seasons; the status of what they requested | Files, sizes, paths, releases, history, tags, monitoring, profile |
| Calendar | Dates of what they requested, and whether each is available | Anything else; search buttons |
| Account | Their password, language, date and appearance choices | Library, Wanted, Add, Import, Activity, Cleanup, Settings, System |

Solarr stores no cast, so a title names none.

**One title page for every title.** It is reached by the metadata source's own id, never by
a library address, and is built from metadata alone plus the reader's own requests. It
therefore looks the same whether or not the library holds the title. A library address opened
by a Requester, such as a pasted link, shows the ordinary "not found" page, the same for a
title that exists and one that does not.

### Status

Worked out on each read from the library, its searches and its downloads. No status is stored.
The first that applies:

| Status | When |
| --- | --- |
| Removed | The title is no longer in the library |
| Available | It has a file, and nothing released is missing one. A season still airing says "Available so far" |
| Downloading | A download for it is in progress |
| Partly available | Some of the season is there: "6 of 10 episodes" |
| Not out yet | Nothing of it is released, with its date when known |
| On hold | It is not monitored any more, or its download needs a person. "Ask your admin." |
| Searching | A search for it is queued or running |
| Not found yet | It is monitored and released, and nothing was found. Solarr keeps looking |

## Requesting

- A **movie** or an **audiobook** is one request. For **TV**, the person ticks seasons, and
  each season is one request. Specials are not offered.
- The host adds the title with the admin's defaults, records the request and starts a search
  for what is released and missing. It respects a movie's minimum availability, as automatic
  searches do, so requesting an unreleased film does not fetch a camera recording. A search a
  person starts skips that check, so the request service has to apply it itself.
- **Seasons.** Only the requested seasons are monitored, and a series added by a request does
  not monitor seasons announced later. New episodes of a requested season are picked up.
- **A title the library holds** joins the person's list with its real status. Only the parts of
  the request without a file are monitored and searched for. What has a file is left exactly as
  it is, so a request never starts an upgrade. Folder, profile and tags stay too.
- **A held title that is unmonitored as a whole** may still have episodes marked monitored
  underneath. Before it is switched on, everything is unmonitored except what this and earlier
  requests, by anyone, asked for and is missing; and seasons announced later are not monitored.
- **The same title under another id.** Metadata sources name one title by different ids. The
  host compares every id the source gives for the title with the library, then, for another
  source's title of the same media type, name and year. A match is the held title. Without this
  a second copy would be added and downloaded.
- Asking again for one's own request changes nothing and costs nothing. After a title was
  removed it can be requested again, as a new request.
- If adding fails, for example because the metadata source is down, no request is recorded and
  nothing is counted.

### Limits

Each movie, audiobook and TV season counts as one against its own media type, over the last
seven days. Removing a title gives nothing back. Asking for more seasons than are left is
refused as a whole, with the number left. A title the library already holds counts too: that
bounds how fast anyone could test for private titles by requesting them.

Known and accepted: a request for a title in a private folder answers **Available** although
the person cannot open it in Jellyfin. Linking Jellyfin accounts would settle that later.

## What the admin sees

**Settings → Users**, when the role is Requester:

    Role           [ Requester ▾ ]

    Can request            Limit
    [x] Movies             [ 5 ] a week     [ ] No limit
    [x] TV                 [ 3 ] seasons a week  [ ] No limit
    [ ] Audiobooks         [ 5 ] a week     [ ] No limit

    They can see     their own requests, those titles' pages and dates
    They can't see   the rest of your library, folders, files, downloads,
                     settings or other people's requests

The values above are the defaults of a new Requester. A media type switched on later is not
requestable until it is ticked. One that is off is not listed. Each role in the picker gets
such a summary, and the setup guide carries the full table.

**Settings → General → Requests** holds the root folder and quality profile for each media
type. Both start unset, and until both are set nobody can request that type: the Requester
reads "Movie requests are not set up yet. Ask your admin.", and the Users page links the admin
to the setting. A folder or profile deleted later counts as unset.

**Requests**, a page for admins, lists everyone's requests with person, title, status and date,
newest first, each linking to the title. It appears in the menu once an account is a Requester
or a request exists. It is read-only; the title's own page does the rest.

Editors and Viewers are unchanged. Titles they or admins add are not requests.

**When something goes away:** removing a title leaves the request in the list as "Removed".
Removing an account removes its requests; the titles stay. Changing a Requester to another
role keeps their requests and settings, unused.

## Approaches

**A. A separate area (chosen).** Requesters get their own few pages and server calls, and the
host refuses them every other one. Private by default: a feature added to Solarr later is
hidden until someone includes it, and the list is short enough to test completely. Cost: a few
pages of its own, which reuse the poster, search-result and calendar components.

**B. Filter the existing pages.** Fewer pages, but the Viewer role reaches 78 server calls.
Each, and every later one, would need blocking or filtering, and one missed reveals a private
title. The current metadata search, for example, answers which results the library holds.

A third way, marking titles with a tag per person as some request apps do, was dropped: tags
hold neither dates nor limits, and everybody who reads the library would see them.

## How it works

**Permissions (amends ADR-0054; a new ADR records it).** Role `requester` holds only
`requests.own`. It does not hold `library.read`, so every existing route refuses it without
being touched. `requests.view` lists everyone's requests and belongs to Admin and the API key.
`requests.own` belongs to the Requester alone and needs a signed-in account. Admins and the
API key do not get it, though today both hold every permission by definition. Routes that ask
only for a sign-in keep answering: the session's own, and the API description, which names no
title.

**Routes**, all under `/api/v1/requests`:

| Purpose | Permission |
| --- | --- |
| Search one media type; one title with its seasons; its poster | `requests.own` |
| Request; my requests; what is left; my calendar | `requests.own` |
| Everyone's requests | `requests.view` |
| The defaults: read and set | `settings.manage` |

Their responses are models of their own, never the library's with fields blanked. Media types
and limits per person travel with the existing user routes (`users.manage`).

Five existing behaviours would leak, and must not be reused as they are:

- Discovery search looks results up in the library, to mark them and also to choose between
  two sources that list the same title. The Requester's search does neither.
- The reason a media type could not be searched may name the host's configuration. A Requester
  gets a fixed sentence.
- The change feed names every title that changes. The web app does not open it, or the
  activity notices, for a Requester. Their pages ask again every 15 seconds while visible.
- An error from adding a title can state a path. A Requester gets a fixed sentence, and the
  log keeps the reason.
- Posters are cached on the host, so a held title's would load noticeably faster. Posters for
  Requesters are cached apart from the library's.

**Storage.** One migration:

- `requests`: one row per movie, audiobook or season, so that counting rows is the limit. It
  holds the account (rows go with it), a nullable link to the library title (emptied when the
  title goes), media type, every metadata id of the title, title and year as requested, the
  season if any, and when. The title and year are copied so that a removed one can still be
  named, and the ids let its page find the request whichever source the person came from.
- Per account and media type: whether it may be requested, and the limit, where none means no
  limit.
- The defaults are host settings.

A row states what was asked for, not that it was granted, so an approval state can be added.

**The request itself** runs in one service. It checks the media type, defaults and limit;
resolves the metadata; adds the title or finds it; sets monitoring; records the rows; and then
submits the search. Requests of one account run one after another, so that two quick clicks
cannot pass the limit together. Finding or adding the title is one step at a time for the whole
host, so two people asking for one new title get the same title. Monitoring and rows are one
write. If the host stops between adding and that write, the title exists with nothing monitored,
and asking again completes it.

**Seasons without a TV branch in core.** Core must not ask "is this TV?". A media type that
divides its titles says which parts can be requested from metadata, with a key and a label, and
which part an item belongs to. TV answers with seasons, without specials. Movies and audiobooks
divide nothing, so the whole title is the request.

**CLI.** `solarr user` sets the role, media types and limits. New commands list requests and
read and set the defaults.

## Testing

- The route table test pins every route's permission. A second test signs in as a Requester
  and calls **every** native route, expecting a refusal for all but the few listed. A new route
  fails it until someone decides.
- Search, title, poster and calendar answers are compared byte for byte between a library that
  holds a title and one that does not. The poster test also asserts that the library's cache is
  not read.
- Requests: each kind; a held, missing, unmonitored and wholly unmonitored title; a held title
  under another source's id; a held file below its cutoff, which is not upgraded; later seasons;
  an unreleased film; the limit at its edge and under two simultaneous requests; a failed add;
  removal of title and account; an unset default.
- Each status, from real library and download states.
- Browser checks at desktop and phone width and by keyboard: the Requester's pages, a pasted
  library link, the user form, the admin's list.
- The Sonarr and Radarr compatible APIs are untouched; their existing tests prove it.

## Delivery

Two pull requests. The first has the permissions, storage, service, routes and CLI, and refuses
to give an account the new role. The second has the pages, lifts that refusal, and brings the
setup guide and changelog. Needs #100, whose fix is in review, for audiobook requests.

## My calls, for you to check

These were not discussed; each is easy to change.

1. A person opening a series sees seasons, not single episodes, as the unit to request.
2. The week is the last seven days, not Monday to Sunday.
3. Only Admins see everyone's requests, not Editors.
4. Specials cannot be requested.
5. "On hold" stands for anything that needs the admin, without saying why.
6. A request never causes an upgrade of files you already have, even when you had switched
   monitoring off for that title.
7. Defaults must be chosen by the admin; Solarr does not guess a folder, since that could be a
   private one.

## Left to the builder

Names of routes and fields, page layout within DESIGN.md, how briefly to keep looked-up
metadata, exact wording, and how the parts protocol is shaped.
