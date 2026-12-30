# Requester role: design

Status: approved 2026-12-29. Issue: [#106](https://github.com/solarr-app/solarr/issues/106).

## Intent

A household member signs in, asks for a movie, a series or an audiobook, and follows what
became of it. Today that takes the admin, or a separate request app with its own metadata
and its own copy of the library's state. The admin wants neither another service to run nor
anybody seeing titles they keep private.

**Goals**

- Requesting is direct: what is asked for is added and searched for at once.
- A Requester is shown nothing about the library beyond their own requests, and can change
  nothing but by requesting. How long an answer takes is not guarded.
- The admin decides, per person, which media types may be requested and how many a week,
  and sees plainly what the role shows and hides.

**Not in this work, each a possible follow-up:** approval before a search, signing in with
Jellyfin, "Already available" in search, trending pages, a message when something is ready,
cancelling a request, a folder or quality profile per person.

**It has failed if** a Requester is shown, other than by requesting it, that the library holds
a title; or if a request starts downloads for seasons, episodes or editions nobody asked for.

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
| Calendar | Dates of what they requested, audiobooks included, and whether each is available | Anything else; search buttons |
| Account | Their password, date and appearance choices | Library, Wanted, Add, Import, Activity, Cleanup, Settings, System; the quick-search box (⌘K), start page and notice choices |

Solarr stores no cast, so a title names none.

**One title page for every title.** It is reached by the metadata source's own id, never by
a library address, and is built from metadata alone plus the reader's own requests. It
therefore looks the same whether or not the library holds the title. A library address opened
by a Requester, such as a pasted link, shows the ordinary "not found" page, the same for a
title that exists and one that does not.

### Status

Worked out on each read, for the requested items only: a season's episodes, or the default
edition of a movie or audiobook. No status is stored. The first that applies:

| Status | When |
| --- | --- |
| Removed | The title is no longer in the library |
| Available | It has a whole file, and nothing released is missing one. A season still airing says "Available so far" |
| On hold | Released items are missing and nothing more will come by itself: a finished download of them is not imported yet, or none of them is monitored. "Ask your admin." |
| Downloading | A download of a missing item is in progress |
| Searching | A search for one is queued or running |
| Partly available | Some released items have a file |
| Not out yet | Nothing of it is released, or its minimum availability is not reached; with the date when known |
| Not found yet | None of the above. Solarr keeps looking as it does for anything monitored |

A season always shows its count beside the status, such as "On hold · 6 of 10 episodes".

A finished download stays recorded as in progress while its import waits, so On hold has to be
read from the import's own state: an unresolved import, or failures noted on the download. Some
of these pass without the admin, such as a disk that was briefly full; the status then moves on.
A failed download is no hold, since Solarr looks for another release.

## Requesting

- A **movie** or an **audiobook** is one request, for its default edition. Other editions the
  admin keeps are not touched. For **TV**, the person ticks seasons, and each season is one
  request. Specials are not offered.
- The host adds the title with the admin's defaults, records the request and starts a search
  for what is released and missing. It passes through the same availability gate as automatic
  searches, by the title's own minimum availability; a title a request adds gets the default,
  "released". A search a person starts skips that gate, so the request service has to apply it.
- **Seasons.** Only the requested seasons are monitored, and a series added by a request does
  not monitor seasons announced later. New episodes of a requested season follow that season.
- **A title the library holds** joins the person's list with its real status. Only its requested
  items without a file are monitored and searched for; if none is missing, nothing is changed.
  Folder, profile and tags stay as they are.
- **A book that lost some of its files** counts as missing here and in the status: it is
  monitored, and the automatic repair (ADR-0091) fetches it. The request itself does not search.
- **A held title that is unmonitored as a whole** is switched on only if something requested is
  missing, and then only this request's missing items are monitored. Everything else in it is
  set unmonitored, later seasons included, whatever was marked underneath. The admin's choice to
  stop something someone else requested earlier therefore stands; that request reads On hold.
- **Upgrades.** A request does not look for better versions of files. Its search may still pick
  a season pack for missing episodes, and that pack may replace episodes already monitored and
  worse, by the profile's own rules, as every automatic search does. A pack that covers an
  unmonitored episode is refused, as today. What a request monitors is upgraded later like
  anything else monitored.
- Asking again for one's own request changes nothing and costs nothing, also at the limit. In a
  mixed request, the seasons already requested are taken out first, before counting, monitoring
  and searching, so repeating one the admin has since stopped does not start it again. After a
  title was removed it can be requested again, as a new request.
- If a request cannot be carried out, nothing is recorded or counted.

**Is it the same title?** Sources name one title by different ids, so a request is matched on
every id its source gives against every id the library knows for each title, including those in
its stored metadata. Name and year never decide it: two films can share both, and so can two
recordings of a book. The host refuses rather than guesses when

- the ids point to two titles, or a title of that name and year is held only under another
  source's ids, so that they cannot be compared;
- the folder it would use belongs to another title;
- a held movie or audiobook has no default edition, or the ids belong to another of its
  editions, so that a different recording would be fetched;
- a held series is numbered differently from the source, so that "season 2" may not mean the
  same episodes, or does not have the season yet (the next metadata refresh adds it);
- the title is being removed at that moment.

The Requester reads "This could not be requested. Ask your admin.", and the log says why.

### Limits

Each movie, audiobook and TV season counts as one against its own media type, over the last
seven days. What the person already requested is left out before counting. Removing a title
gives nothing back. Asking for more seasons than are left is refused as a whole, with the number
left. A title the library already holds counts too: that bounds how fast anyone could test for
private titles by requesting them.

Known and accepted: a request for a title in a private folder answers **Available** although
the person cannot open it in Jellyfin. Linking Jellyfin accounts would settle that later. A refused
request is not counted, and one reason for refusing is a similar title in the library. The
message is the same for every reason, a failing metadata source included, so it proves nothing.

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

**When something goes away:** removing a title leaves the request in the list as "Removed", for
good: adding the title again later does not revive it. Removing an account removes its requests;
the titles stay. Changing a Requester to another role keeps their requests and settings, unused.
Making someone a Requester ends all their sessions. Taking a media type away from someone stops
new requests; what they already requested stays in their list, with its page, poster and dates.
While a media type is switched off for the whole host, its requests are hidden.

## Approaches

**A. A separate area (chosen).** Requesters get their own few pages and server calls, and the
host refuses them every other one. Private by default: a feature added to Solarr later is
hidden until someone includes it, and the list is short enough to test completely. Cost: a few
pages of its own, which reuse the poster, search-result and calendar components.

**B. Filter the existing pages.** Fewer pages, but the Viewer role reaches over 80 server calls.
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

These existing behaviours would leak, and must not be reused as they are:

- Discovery search looks results up in the library, to mark them and also to choose between
  two sources that list the same title. The Requester's search does neither.
- The reason a media type could not be searched may name the host's configuration, and an error
  from adding can state a path. A Requester gets fixed sentences, and the log keeps the reason.
- The candidate poster lookup tries every media type and answers from what others searched.
  The Requester's poster call names a media type they may request or have requested, and caches
  apart from the library, so that Requesters cannot fill the library's cache.
- Library posters may stay in a browser for a year. They gain `Vary: Cookie`, so that another
  account signing in to the same browser does not get them without asking the host. Copies a
  browser kept from before this version stay until they expire or its cache is cleared; they
  can only be reached by their exact address.
- The change feed names every title that changes, and an open stream sends what arrives before
  it checks its session, and never checks what the session may do. It must check both after
  waiting and before sending. The web app opens neither the feed nor the activity notices for a
  Requester; their pages ask again every 15 seconds while visible.
- A browser tab drops what it has read when it sees nobody signed in, but not when another tab
  has meanwhile signed in someone else. It must drop everything whenever the account or its
  permissions differ from those it read under, and tabs must tell each other of a sign-in.
- Saved preferences hold folder and profile choices made in an earlier role. A Requester's
  answer leaves those out.

In the web app, `/` and the brand link open Requests, and the shell leaves out the quick-search
box, which reads the library and links to pages they lack.

**Storage.** One migration:

- `requests`: one row per movie, audiobook or season, so that counting rows is the limit. It
  holds the account (rows go with it); the title's owner and key; media type; every metadata id;
  title and year as requested; the part's key and label, if the title has parts; and when. The
  copies let a removed title still be named, and the ids let its page find the request whichever
  source the person came from.
- Owner and key are plain columns, not a foreign key to the title's row: every metadata refresh
  deletes and inserts that row again, which would turn requests into "Removed". The real removal
  clears them in its own transaction.
- Per account and media type: whether it may be requested, and the limit, where none means no
  limit.
- The defaults are host settings.

A row states what was asked for, not that it was granted, so an approval state can be added.

**The request itself** first asks the metadata source, outside any lock. Then one write on the
host's write coordinator does the rest: check the permission, media type, defaults and limit;
find or add the title; set monitoring; and record the rows. All of it happens or none, and no
other write can come between, so there are no further locks. Adding a series today also fetches
scene numbers over the network; that has to happen before the write.

The search is submitted after the write. If another search already covers some of the items, or
the host stops at that moment, nothing is lost: the title is monitored, and the periodic search
or the indexers' feeds pick it up, unless the admin switched those off.

**Seasons without a TV branch in core.** Core must not ask "is this TV?". A media type that
divides its titles already says which group an item belongs to. It additionally says which of
those groups can be requested from metadata alone, by the same keys. TV answers with seasons,
without specials. Movies and audiobooks divide nothing, and say which edition is the default.

**CLI.** `solarr user` sets the role, media types and limits. New commands list requests and
read and set the defaults.

## Testing

- The route table test pins every route's permission. A second test signs in as a Requester
  and calls **every** native route, expecting a refusal for all but the few listed. A new route
  fails it until someone decides.
- Search, title, poster and calendar answers about titles the person did not request are compared
  byte for byte between a library that holds them and one that does not. The poster test also
  asserts that the library's cache is not read.
- Requests: each kind; a held, missing, unmonitored, incomplete and wholly unmonitored title;
  the id of a second edition; a movie without a default edition; a season the library does not
  list yet; a repeat of a stopped season together with a new one; a held title under another
  source's id; two films of one name and year; two recordings of one book; a differently
  numbered series; later seasons; an unreleased film; the limit at its edge, with a repeat, and
  under two simultaneous requests; a failed add; a refresh, after which the request still
  stands; removal of title and account; an unset default.
- A partly held season whose search finds a pack.
- Each status, from real library, import and download states, including a stuck import.
- An Admin made a Requester loses every session, and an open change feed sends nothing after
  that, a change made at once included. With two tabs open, signing in as somebody else in one
  clears the other.
- Browser checks at desktop and phone width and by keyboard: the Requester's pages, a pasted
  library link, the user form, the admin's list.
- The Sonarr and Radarr compatible APIs are untouched; their existing tests prove it.

## Delivery

Two pull requests. The first has the permissions, storage, service, routes and CLI. The second
has the pages, offers the role under Settings → Users, and brings the setup guide and changelog.
No release is made between them.

## My calls, for you to check

These were not discussed; each is easy to change.

1. A person opening a series sees seasons, not single episodes, as the unit to request.
2. The week is the last seven days, not Monday to Sunday.
3. Only Admins see everyone's requests, not Editors.
4. Specials cannot be requested.
5. "On hold" stands for anything that needs the admin, without saying why.
6. A request that cannot be matched safely is refused, rather than risking a duplicate or the
   wrong title.
7. Defaults must be chosen by the admin; Solarr does not guess a folder, since that could be a
   private one.

## Left to the builder

Names of routes and fields, page layout within DESIGN.md, how briefly to keep looked-up
metadata, exact wording, and how the parts protocol is shaped.
