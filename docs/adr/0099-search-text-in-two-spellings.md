# ADR-0099: A title is searched as written, then cleaned

- Status: Accepted
- Date: 2026-12-30
- Issue: [#152](https://github.com/solarr-app/solarr/issues/152)
- Relates to: ADR-0018 (plugin contract), ADR-0054 (alternate titles), ADR-0061
  (structured TV searches)

## Problem

Only the structured series search cleaned a title as upstream's
`SearchCriteriaBase.GetCleanSceneTitle` does. Films, audiobooks and the free-text
series search sent it as written, so an indexer that wants every word was asked for
`Ocean's` where most releases say `Oceans`.

Sending the cleaned text instead, as upstream does, loses releases. Measured across
ten torrent indexers through Prowlarr (both private and public, covering movies, TV,
anime and audiobooks), scoring returned releases with Solarr's own matcher:

- *Ocean's Eleven* 2001 matched 3 as written and 0 cleaned on a private movie/TV
  indexer, and 23 written vs 30 cleaned (52 combined) on a public indexer.
- *Fast & Furious* 2009 matched 3 as written and 0 cleaned on both a private indexer
  and a public movie indexer.
- *E.T. the Extra-Terrestrial* 1982 matched 7 as written and 0 cleaned on a private
  indexer, and 70 vs 9 on a public indexer.
- *Grey's Anatomy* S20E01 matched 0 as written and 16–35 cleaned across three public
  indexers.
- *Komi Can't Communicate* S01E01 matched 0 as written and 3 cleaned on a
  `searchEngine="raw"` anime indexer, while *Frieren: Beyond Journey's End* matched
  8 as written and 5 cleaned on a default-engine anime indexer.
- *Re:ZERO -Starting Life in Another World-* returned 0 results as written on three
  anime indexers (because `-Starting` acts as an exclude operator) and 50, 2 and 5
  cleaned.
- On a private audiobook indexer, written and cleaned matched identically; on two
  public indexers, *Ender's Game* and *Les Misérables* gained matches by searching
  both, while cleaned-only dropped matches on *Ender's Game* and *Angels & Demons*.

Both spellings are in use, across films, series, anime and audiobooks.

## Decision

1. `solarr.media._search_text` holds the one set of rules, for every kind. A media
   module still decides what else a search names, and may prepare its text first: an
   audiobook takes the author out of the title before the cleaning, and keeps the
   author's initials apart (`George R R Martin`).
2. A free-text search sends the title as written first, unchanged. The cleaned
   spelling follows as a second query only when it names a word the first does not
   or removes a leading `-`/`+` search operator on a word (`-Starting`). A dropped
   leading `The`, or other punctuation between the same words, sends none. Second
   spellings come after every other query, and outside their limit of 16, so they
   never replace one.
3. The rules are upstream's with two corrections: marks that are part of a word
   (Japanese, Hindi) stay, and Korean stays composed. A title with nothing left is
   sent as written.
4. `IndexerQuery` gains `search_title`, the cleaned title for a structured search,
   and `respelled`, which marks the second query. Both are additive, so the contract
   version stays 1. The built-in adapter answers a respelled query with nothing where
   the structured `tvsearch` used identifiers or an exact `title` parameter. On a
   `q`-only `tvsearch`, it sends the opposite spelling from the first query (as
   written on a cleaned engine, cleaned on a `raw` engine) so neither misses releases
   spelled the other way.
5. The name a download is shown by stays the title as written.

## Alternatives

- **Send only the cleaned text**, as upstream: loses releases found today.
- **Clean in the adapter**: other indexer plugins would not get it, and an adapter may
  not import the application.
- **Always send both**: doubles requests for titles where nothing can be gained.
- **Rules per kind**: the same spellings occur in every kind, so there is nothing yet
  to tell apart. A module can prepare its text when there is.

## Consequences

A title with an apostrophe, `&`, an accent or closed-up initials takes up to two
requests per indexer instead of one, within the same time limit. An indexer plugin that
ignores the new fields searches both texts.
