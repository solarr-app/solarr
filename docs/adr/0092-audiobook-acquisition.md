# ADR-0092: audiobook acquisition

- Status: accepted; implemented
- Amended: 2026-12-29, an incomplete book takes an equal release ("Regrading");
  2026-12-29, what an indexer states beside the name, and dramatized and full-cast
  productions ("Matching"); 2026-12-31, indexers synced as Readarr start searched
  ("Indexers", [ADR-0100](0100-readarr-indexer-sync.md));
  2027-01-01, release NFO narrator and runtime enrichment for unclear usenet
  audiobooks ("Matching", [#118](https://github.com/solarr-app/solarr/issues/118))
- Date: 2026-12-29
- Scope: which release is which book, what an automatic grab may take, what a
  finished download must show before it is placed, and which indexers are asked
- Builds on: [ADR-0089](0089-audiobook-media-model-and-first-party-types.md),
  [ADR-0090](0090-media-reader-seam-and-quality-domains.md),
  [ADR-0091](0091-multi-file-item-assets.md)

## Context

A release name for an audiobook has no fixed shape, and several recordings of
one book can share title and author. A download is one file or many, and its
length can look right while a chapter is missing or a second book is in it. A
wrong grab, and above all a wrong replacement, costs more than a release a
person has to take by hand.

## Decision

### Matching

The library's own titles, authors, narrators, series and ASINs are looked up in
the name; the name is never split into fields first. A release found without a
search is a book's when the name states its ASIN, or its title and an author.
A release found by searching for a book must state that book's title or ASIN.

A number in a title or in the book's own series position may be written in
digits, Roman numerals or English words, with or without "book" before it. A
title that fits only this way loses to another book whose title, with its series
position, fits as well.

Digits that state a size, a bitrate, a running time or a number of discs do not
end a title, unless the title holds the whole statement ("24 Hours") or the name
states the book's own ASIN: "Station [11 CD]" and "Station 11 CD" are not
"Station Eleven". A title the library itself writes with those digits still
matches before "CD" outside a bracket: that is "Station 11" on disc.

- **Refused, also for a person:** the name states the ASIN of another recording
  in the library, or contradicts the recording (abridged or unabridged, another
  narrator, another language, a running time outside the limits of "What counts
  as a whole book" once rounding is allowed for). A name that omits one of these contradicts
  nothing. A narrator is stated by "read by" and the like: "narrated by",
  "performed by", "Narrator:", "Narr.", "gelesen von", "lu par", "leído por".
  Between
  recordings of one title and author, a narrator's full name anywhere else in
  the name, as Solarr's own `{Narrator}` naming writes it, also states which one,
  unless those words are the title's or the author's, or both recordings have
  that narrator.
- **Automatic grabs are strict.** The name must say who wrote the book and give
  the title on its own, every word must be explained (title, people, series and
  its number, year, format and other technical words), a subtitle may not be
  left out, an ASIN that is not the book's refuses, and so does a second
  recording in the library that fits as well. An ASIN of the book itself stands
  in for the rules on the title's standing, its subtitle and a second recording.
- **Dramatized and full-cast productions**, as
  [ADR-0089](0089-audiobook-media-model-and-first-party-types.md) derives them.
  A name that states one contradicts a plain reading, and is refused also for a
  person, unless it states the recording's own ASIN. It explains the words only
  for a recording known to be that production: GraphicAudio is also dramatized
  and full-cast, a radio drama is also dramatized, and nothing else follows from
  another. For any other recording a person decides.
  - A name that states no production is not taken unasked for a recording known
    to be one, since such a name is mostly the plain reading's. One of its
    narrators in full, or its ASIN, settles it.
  - A dramatization sold in parts needs its part in the name, or its ASIN.
  - "Part 1", "1 of 2" and "Part 1 and 2" are read whole, for any recording. A
    numbered title or the series position never explains only some of it:
    "Rocky (2 of 2)" is half of "Rocky", not "Rocky II".
  - A title the indexer states may name the production and its part too. It
    agrees only when the recording is that production, and never states it for
    the name.
  - That the library's recording of another book is a plain reading does not rule
    that book out where a title fits only by its number: "The Chosen 1
    (GraphicAudio)" may be a dramatization the library lacks.
  - A second recording that fails these rules does not count as fitting as well,
    so of two the release goes to the right one.
- **A person may overrule** what only the strict rules refuse.
- **What the indexer states beside the name** (`Release.author`, `book_title`,
  `languages`, `lead_narrator`, `runtime_minutes`, `abridged`, `asin`) is
  evidence of its own. A stated author stands in for one the name leaves out,
  in a search and in the feed. A stated language counts as one in the name
  does. A stated title never stands in for the name's: it only confirms or
  contradicts. The release needs a person when the stated author is not one of
  the book's, when the stated title is another or says more than the book's,
  when the indexer states an unknown ASIN, and when name and indexer state
  different languages, whichever of them is right.
  Explicitly labeled facts in an audiobook indexer's description—a lead
  narrator credit, a single labeled running time, an explicit abridged/unabridged
  field, or a single labeled ASIN / Audible URL (with HTML and BBCode stripped)—can
  contradict a mismatched recording before download and distinguish recordings
  with identical names. A search term, posting date, conflicting values, or
  prose mentions without a label do not identify a recording.
  For an unclear usenet audiobook release whose indexer supports it, Solarr may
  fetch the release's NFO or detail document (``t=getnfo&raw=1`` with ``t=info``
  fallback), read explicitly labeled narrator, running time, abridgement and
  ASIN facts, and treat them as stated evidence for matching, preference and
  production settlement. NFO lookups are cached, paced and capped per search,
  stop for indexers that report unsupported or rate-limited, and never fail or
  back off a search.
  These values are not stored with a grab, so nothing after it relies on them.

### What counts as a whole book

The download is checked from what ffprobe reads of every file, before anything
is placed, for automatic and manual grabs alike. It must be one book: not a
volume folder, not files of several folders (disc folders aside), ASINs or
albums, not an `.m4b` named unlike the files beside it, and not a lone file that
calls itself part 2 or later.
Several files must have an order without gaps or repeats, and hold every track,
disc or part a count in their tags or names states.

- **90 to 110 %.** When the recording's runtime and every file's length are
  known, the total must lie within 90 to 110 % of it. With no runtime on record
  and a file of the book present, the present files' stored length takes its
  place, but a difference refuses nothing: the present files may be the wrong
  ones, and refusing would fetch one release after another. There, and where
  their length is not known for each of them or one is missing, nothing is
  replaced and the download is held. With nothing present and no runtime, no
  length is checked. A runtime of 0 is none.
- **1 %.** A tag naming the ASIN of another recording in the library refuses. An
  unknown ASIN may be the same recording in another marketplace: it refuses only
  when the measured length differs from the recording's by more than 1 %, or the
  recording's runtime is unknown. With no ASIN of its own, or a length that
  cannot be read, the tag decides nothing.
- Audio tagged with one other language, or tagged abridged for an unabridged
  recording, is refused.

An audio file that is a symbolic link is never followed, and the download is
held for a person, with or without a file present. So is one with a link to a
folder, or a link without a target whose name does not say that it is something
else, such as a cover: either may stand for chapters. A download client names
every link it finds and lists nothing from inside a linked folder.

A damaged file fails the acquisition and blocklists the release, however it was
grabbed. A refused check fails it too, but blocklists only an automatic grab. A file that is still being written, or not yet read,
holds the download. A download not every file of which could be read never
replaces a present file.

Narrators in tags are not checked: `media_info` keeps no narrator tag, and the
common tags that could hold one (artist, composer) do not say reliably that they
do.

### Regrading

What was read outranks the name: the download's quality is the lowest its files
grade to, and it is stored before anything is placed. When an automatic grab's
files are not what its name said, the profile must allow that quality and it
must be strictly better than the present file, so two equally mislabelled
releases never take turns. A book that lost some of its files is repaired by
one that is no worse (ADR-0091, "Automatic repair"). With upgrades off, only a revision of the present
quality replaces it.

A release imported before is not grabbed automatically again while the book has
a file, when its files were not what its name said, or when a person cleared
that import from the queue and no quality was recorded for it. The release that
brought the files of a book now due a repair is the exception. The default audiobook profile allows `unknown`, ranked lowest.

### Indexers

`audiobook_categories` says where an indexer is searched for audiobooks, by
search and by a feed of its own; blank means `3030`, `none` means never. A
release is judged only for the quality domain whose feed brought it. Indexers
provisioned by a Sonarr or Radarr-shaped client, and those synced before this
setting existed (migration `0066`), start at `none`, and a later sync leaves a
person's value alone. Those of a Readarr-shaped client start with the categories
it states ([ADR-0100](0100-readarr-indexer-sync.md)). When no indexer searches for
audiobooks, a search says so.

### Notifications

Audiobook imports and upgrades are announced, none while audiobooks are off. Grabs are
not, for any kind. This narrows the
[audiobook design](../superpowers/specs/2026-12-27-audiobook-support-design.md)
§7, which also names grabs.

Sonarr and Radarr webhook formats cannot state a book, so they send nothing for
one ([ADR-0090](0090-media-reader-seam-and-quality-domains.md)); the webhook's
`solarr` format states every kind. A notifier is sent a kind other than movies
and series only when its manifest capabilities name it, so one written before
this never receives a shape it does not know.

## Alternatives considered

- **Parsing a name into author and title.** Names are too irregular, and a wrong
  split finds the wrong book.
- **Fuzzy or scored matching.** A score accepts sequels and bundles that share
  most words with the book.
- **Trusting the name's format.** A mislabelled release would pass as an upgrade.

## Consequences

- Releases with words no rule explains, among them many good ones, need a person.
- A wrong recording that its name does not betray is fetched once and refused at
  import when its runtime or tags differ. Another narrator with a similar
  runtime is not noticed.
- An audiobook filed under a film category is found by neither search nor feed,
  unless that category is added to the indexer's Audiobook categories.
- When a series is named like one of its books, "Dune, Dune Messiah" is read as
  series and title, so a bundle named that way is fetched once and refused by
  its length.
- A missing last chapter goes unnoticed when nothing states how many there are
  and what is there stays within the length limit.
- Without a working ffprobe, a missing book can still be imported on what its
  file names show, but no present file is replaced.
