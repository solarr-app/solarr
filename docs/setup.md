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

Search on the **Add** page, pick the root folder and profile, and choose whether to
start a search at once. From then on Solarr acquires monitored titles in three ways:

- **RSS sync** reads what each indexer recently published, every 15 minutes.
- **The missing search** works through missing and below-cutoff items, 25 every 6 hours.
- **You**, from a title's page: search automatically, or compare the releases and pick
  one.

Follow downloads under **Activity**. A finished download is imported within about a
minute. **Wanted** lists what is still missing, and why.

## Audiobooks

Audiobooks are a beta and start switched off; switch them on under Settings → General.
That also adds the quality profile **Any Audiobook**, which you can edit, unless you already
have an audiobook profile.
Switching them off again hides them and stops searching for them, but deletes nothing, and
a download already sent is still finished. Indexers added by Prowlarr need
[their audiobook categories set](connecting-apps.md#audiobooks).

### Audiobookshelf

[Cleanup](#review-old-audiobooks) can ask Audiobookshelf what has been listened to. Under
Settings → Media servers, add **Audiobookshelf** with the address you open it at and an API
key from its Settings → API Keys. The key must belong to an administrator, because only an
administrator can read every account's listening history. Audiobookshelf is offered only
while audiobooks are on, and Solarr only reads from it.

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
