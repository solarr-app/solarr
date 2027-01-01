# Set up your library

This takes a running Solarr ([install it](installation.md) first) to a library that
finds, downloads and files titles by itself. The **Library** page shows the same
steps as a checklist until they are done.

## Configure Solarr

1. **Root folders:** Settings → Media management. Add one for movies and one for
   series, such as `/srv/data/media/movies` and `/srv/data/media/tv`. They must
   exist, be writable by Solarr, and be given as Solarr sees them, which in Docker
   means the path inside the container.
2. **Metadata sources:** Settings → Metadata sources. A new Solarr starts with TMDB,
   TheTVDB and TVmaze, so movies, series and anime can be found without a key. If yours
   has no TheTVDB source, add one for anime; it needs no key. Add each anime series
   from its TheTVDB search result. A source you add answers before the ones Solarr
   starts with, and your own answer in the order you added them. If you added both
   TVmaze and TheTVDB yourself, TVmaze first, remove TVmaze and add it again:

   | Source | Covers | Needs |
   | --- | --- | --- |
   | TMDB | Movies | Nothing; your own free API key or access token is optional and replaces Solarr's shared access |
   | TVmaze | Series | Nothing |
   | TheTVDB | Series, and the absolute numbers anime needs | Nothing; your own API key is optional and replaces Solarr's shared access (some keys also need a subscriber PIN) |

3. **Indexers:** Settings → Indexers. Add Newznab and Torznab indexers by hand, or
   [let Prowlarr add them](connecting-apps.md#prowlarr).
4. **Download clients:** Settings → Download clients. Solarr supports qBittorrent and
   SABnzbd. Keep a **category** set: it is how Solarr tells its own downloads from the
   rest, and removing finished or unused downloads needs it. In SABnzbd the category
   must already exist.
5. **Quality:** Settings → Profiles decides which qualities are accepted, their order
   and when to stop upgrading. [Recyclarr](connecting-apps.md#recyclarr) can sync the
   TRaSH guides instead, and Settings → Custom formats imports and exports upstream's
   JSON documents.

Use **Test** on each connection before saving it.

## Add titles

Search on **Discover** (`/discover`) under the **Movies**, **TV**, or **Audiobooks**
(when enabled) tab, open a title, and press **Add**. For a new title, the compact Add
modal opens pre-filled with your **Default add destinations** (root folder and quality
profile, plus movie minimum availability or series numbering) — set them under
Settings → Household → **Requests** first. Titles already in your
library show **Open in Library**; those that still have missing or unmonitored items
add in one click without requiring defaults.
From then on Solarr acquires monitored titles in three ways:

- **RSS sync** reads what each indexer recently published, every 15 minutes.
- **The missing search** works through missing and below-cutoff items, 25 every 6 hours.
- **You**, from a title's page: search automatically, or compare the releases and pick
  one.

Follow downloads under **Activity**. A finished download is imported within about a
minute. **Wanted** lists what is still missing, and why.

## Let others request titles

**Household requests** are a beta and start switched off. Turn **Household requests** on under
Settings → Household → **Requests** first. Switching it off again hides the Requester role, automatic external
Requester sign-in, and weekly limits without deleting anything: existing Requester accounts keep
their role, limits and requests, already requested titles keep monitoring and downloading, and a
signed-in Requester sees a single page saying requests are switched off. Admins, Editors, and
Viewers can always use **Discover** (`/discover`), and Admins and Editors keep `/requests` open.

A **Requester** is an account for someone at home. They search, ask for movies, TV seasons
and audiobooks, and follow their own requests. What they ask for is added and searched for
at once, without your approval. Set up your library first (above): a request is found and
downloaded with the same sources, indexers and download clients.

1. **Switch household requests on.** Settings → Household → **Requests**, tick **Household requests**, then **Save**.
2. **Tune default request limits (optional).** Under **Default request limits** on the same page,
   configure starting weekly allowances per media type. Requesters inherit these live defaults
   automatically unless overridden per user.
3. **Choose where titles go.** Under **Default add destinations** (always visible on the same page),
   pick **Root folder for …** and **Quality profile for …** for each media type, then
   **Save request defaults**. Both start as **Not set**, and nobody can request a type until both
   are set.
4. **Add the person.** Settings → Household → **Users** → **Add a user**. Enter a **Username**, choose the
   role **Requester**, leave media types on **Use host default** (or customize per kind), and give
   them the password.

   | Can request | Built-in default | Limit counts |
   | --- | --- | --- |
   | Movies | on, 5 a week | movies |
   | TV | on, 3 seasons a week | seasons |
   | Audiobooks | off, 5 a week | audiobooks |

   Audiobooks are listed only while they are [switched on](#audiobooks) under Settings → **General**.
   Tick **No limit** to lift a limit.
5. **They request.** They sign in and land on **Discover** (`/discover`), pick **Movies**, **TV**
   or **Audiobooks**, search, open a title and press **Request movie** or **Request audiobook**.
   For TV they tick seasons. They follow their own requests under **My requests** (`/requests`).
6. **You follow.** Open **Discover** from the sidebar (use **Manage** to return to the operator
   shell), then **Requests** (`/requests`) to see everyone's requests. Clicking a row opens its
   **Discover** page; held titles also carry a secondary **Library** link.

To make an existing account a Requester, pick **Requester** under its role. This signs that
person out everywhere. To change what a Requester may ask for, use **Edit requests** in the
account's row menu, or select multiple Requesters in **Users** to bulk-edit limits or reset them
to host defaults. Changing a Requester to another role keeps any custom overrides; removing an
account removes its requests while leaving library titles untouched.

The [command line](cli.md#requests) does the same.

### What a Requester sees

| Area | Shown | Not shown |
| --- | --- | --- |
| Requests | Their own requests and each one's status | Other people's requests or names |
| Search | Titles of the media types they may request, held or not, and which are available | That you hold a title without files; quality and folder choices |
| A title | Poster, year, description, genres, length, rating; author and narrator; seasons; which are available; the status of what they requested | Files, sizes, paths, releases, history, tags, monitoring, profile |
| Calendar | Dates of what they requested, audiobooks included, and whether each is available | Anything else; search buttons |
| Account | Their password, date and appearance choices | Library, Wanted, Import, Activity, Cleanup, Settings, System (and `/add` returns 404); quick search, start page and notice choices |

Search marks what is already there as **Available** or **Partly available**. This is for
every title in your library, **including one in a folder that the person may not open in
your media server**. Solarr does not know who may open which folder, so the title's page
says "Can't find it? Ask your admin."

Posters that a browser saved before this version stay in it until its cache is cleared.
This matters only if the same browser was used by an account that could see your library.

### Limits

- A limit counts the last seven days, for each person and media type. Each movie,
  audiobook and TV season is one.
- Asking again for one's own request costs nothing. So does a title that is already
  available, which cannot be requested.
- Asking for more seasons than are left is refused as a whole.
- Removing a title gives nothing back.

### What a request does

- A series that a request adds has only the requested seasons monitored. Later seasons are
  not. The same holds for a series that was unmonitored as a whole.
- In a series you already monitor, a request only adds the missing episodes of the
  requested seasons. Everything else stays as you set it.
- Specials cannot be requested.
- A title already in your library keeps its folder, profile and tags. **Further seasons of
  a series stay in that series' folder.**
- A request does not look for better files. Its search may still pick a season pack for
  missing episodes, and that pack may replace monitored episodes of lower quality, as any
  automatic search does.
- It waits until the title is released.

**Anime.** Under **TV**, **Anime (optional)** gives anime its own folder and quality
profile. Left as **Same as TV**, each uses the TV choice. Solarr takes a new series for
anime when its source lists the genre "Anime", or "Animation" with Japanese as the original
language. A series already in your library stays where it is. Anime counts as TV.

### When a Requester asks you

| They read | What to check |
| --- | --- |
| "… requests are not set up yet. Ask your admin." | Settings → General → Default add destinations; a deleted folder or profile counts as not set |
| "This could not be requested. Ask your admin." | **System → Events** says why, for example: the source did not answer, or Solarr cannot tell which of your titles is meant |
| **On hold** | A finished download is waiting to be imported (**Activity**), or the missing items are not monitored |
| **Not found yet** | Solarr keeps looking. Search by hand from the title's page |
| **Removed** | The title was removed. They can request it again |

## Audiobooks

Audiobooks are a beta and start switched off; switch them on under Settings → General.
That also adds the quality profile **Any Audiobook**, which you can edit, unless you already
have an audiobook profile.
Switching them off again hides them and stops searching for them, but deletes nothing, and
a download already sent is still finished. Prowlarr adds audiobook indexers through
[an application of their own](connecting-apps.md#audiobooks).

### Audiobookshelf

[Cleanup](#review-old-audiobooks) can ask Audiobookshelf what has been listened to. Under
Settings → Media servers, add **Audiobookshelf** with the address you open it at and an API
key from its Settings → API Keys. The key must belong to an administrator, because only an
administrator can read every account's listening history. Audiobookshelf is offered only
while audiobooks are on. Solarr only reads from it, unless you turn on
[**Update library**](#show-new-files-in-your-media-server).

Audiobookshelf reads a book's ASIN from its folder name, as in
`Dune {Scott Brick} [B002V1OF70]`. Solarr's default audiobook naming writes it there for each
book you add, and leaves it out when the book has none. A tag or metadata file that Audiobookshelf ranks above
the folder name can still state another ASIN.

A book keeps the folder it was added with, so these need a step from you:

- **If you ever saved audiobook naming**, even one field of it, all of it stays as it is.
  Under Settings → Media management, add `{ [Asin]}` to the end of both book folder
  templates. It applies to books added after that.
- **A book added earlier and not yet downloaded:** remove it and add it again.
- **A book already in your library**, of one file or several: match it by hand in
  Audiobookshelf. Organize renames files and never the book's folder, so it does not help.

### Review old audiobooks

On the Cleanup page, choose the Audiobookshelf connection and **Scan**. A book is a
candidate when no account has listened to it and Audiobookshelf added it long enough ago.
It is a review only: nothing is deleted or changed.

- A book is matched by the ASIN Audiobookshelf has for it, which must be that of the
  recording in your library. Without one the book reads as unmatched.
- Listening counts for every copy with the same ASIN, and a listened copy without an ASIN
  for every copy of the same title. Reading a book's ebook counts as listening to it.
- A null playback position that a player left behind makes the book unknown.
- A `keep` tag on the book in Audiobookshelf protects it.
- Listening through a public share link is not seen.
- A book removed from Audiobookshelf and added again keeps its played history when its ASIN
  or title is the same. It loses it when both changed, or when it was only marked finished
  by hand and never played.

## Show new files in your media server

Solarr can tell Jellyfin and Audiobookshelf when it imports, renames or deletes a file, so
they need not wait for their own scan. Under Settings → Media servers, open the connection
and set **Update library** to **After each change**. It is off until you do.

- Solarr waits until nothing has changed for ten seconds, a minute at most, and then
  reports everything at once.
- When the server does not answer or is busy, Solarr tries again every minute, ten times.
  When Solarr stops it asks once more; after that it is left to the server's own scan.
- **Jellyfin** reads the title's folder again, or for a new title the library folder that
  holds it. If it sees your library under another path
  than Solarr, as with different Docker mounts, fill in **Folder in Solarr** (such as
  `/data/media`) and **Same folder in Jellyfin** (such as `/media`). Without that, Jellyfin
  ignores the folders it does not know and reports no error. A deleted or renamed film can
  stay listed under its old file until Jellyfin's own library scan.
- **Audiobookshelf** scans the whole library that holds the book. When it sees your books
  under another path, it scans every book library.
- Removing a title from Solarr together with its files is not reported.

## Bring in files you already have

Add the titles first, then open **Import** and choose the folder. Solarr proposes
which title and episodes each file is; nothing changes until you confirm. It hardlinks
or copies, so the originals stay where they are.

## Move from Sonarr or Radarr

Solarr reads the old database without changing it. Stop Solarr first; the import needs
its database to itself. With Docker:

```bash
docker compose stop solarr
docker compose run --rm -v /path/to/sonarr.db:/import/sonarr.db:ro solarr \
  solarr --database /data/solarr.db import sonarr /import/sonarr.db
docker compose start solarr
```

Without Docker:

```bash
uv run solarr --database solarr.db import sonarr /path/to/sonarr.db
```

Use `radarr` for a Radarr database. Copy the database while the old application is
stopped, so that nothing recent is left in its write-ahead log.

| Imported | Set up again in Solarr |
| --- | --- |
| Titles, episodes and what is monitored | Indexers (or let Prowlarr add them) |
| The files each title already has | Download clients |
| Root folders and naming formats | Metadata sources |
| Quality profiles and custom formats | Notifications and tags |
| Alternative titles and scene numbers | History and blocklist start empty |

Anything Solarr could not translate is listed in the notes the import prints. Read
them before going on. Importing the same database again updates what is there and
does not make duplicates.

Paths are imported as they are. If the old application saw your library at `/tv`, mount
it at `/tv` in Solarr too.

Before you let Solarr download, turn off searching and importing in Sonarr and Radarr:
two managers on one library will work against each other. Keep them until you are happy
with the result.

## Troubleshooting

Start with **System → Status**, which checks every connection, folder and disk and says
what to do, then **System → Events** for the log. An entry under Activity states its own
problem.

| What you see | Likely cause |
| --- | --- |
| A finished download waits, saying the folder "does not exist on this host" | The download client and Solarr see it at different paths. Give both [the same folder at the same path](installation.md#give-solarr-and-the-download-client-one-shared-folder) |
| Imports take long, or use disk space twice | Downloads and media are on different mounts or filesystems, so files are copied instead of hardlinked |
| "Permission denied" on import | Solarr's user (uid 1000 in Docker) cannot write to the title's folder |
| A search finds nothing, or only rejected releases | Search by hand from the title's page: every release is listed with the reason it was refused |
| An indexer is never asked | It failed repeatedly and is being left alone for a while; Status shows until when |
| Several indexers from Prowlarr fail at once | The cause is probably in Prowlarr. See [below](#prowlarr-indexers-fail-together) |
| Saving fails with "invalid request origin" | Behind a proxy, `SOLARR_PUBLIC_ORIGIN` must be [the address in your browser](installation.md#behind-a-reverse-proxy) |
| Pages do not update by themselves | The proxy holds back [live updates](proxy-streaming.md) |
| Nobody can sign in | Stop Solarr and [set a new password](cli.md#accounts) with `--database` |

When reporting a problem, include the version from System → Status, and remove API keys
and private addresses from any log.

### Prowlarr indexers fail together

Solarr searches these indexers through Prowlarr, not on their own sites. When several
fail at once, open one in Prowlarr and press **Test**. If it fails there, the fix is
there too. "Blocked by CloudFlare Protection" means Prowlarr needs a working
[FlareSolverr proxy](https://wiki.servarr.com/prowlarr/settings#indexer-proxies), which is
set up in Prowlarr, not in Solarr. If you already have one, check that it is running: when
it stops, every indexer that uses it fails.

Once **Test** passes in Prowlarr, edit the same indexer in Solarr, under Settings →
Indexers, and press **Test** to end Solarr's back-off early. An indexer synced for both movies and
series is listed twice; test both. Keep to that order: a pass in Solarr alone proves
little, because Prowlarr can answer it without asking the site.

If an indexer works in Prowlarr but times out in Solarr, raise **Timeout** on its entries in
Solarr. The default is 10 seconds and the most is 90; the first request through
FlareSolverr often needs more than 10, and can take 60 or more.
