# ADR-0050: Media-owned configurable naming for future imports

Status: accepted (2026-09-25). Supersedes the fixed-name
part of ADR-0021 Decision 4; ADR-0028 Decision 11 (naming config deferred) is
resolved by Decision 7 below.

## Problem

Solarr named every import with fixed strings: `Title (Year)[ - edition-key]`
for movies, `Title/Season NN/Title - SnnEnn[Enn…]` for episodes, and
`Title (Year)` for a new target's folder. Operators need to choose supported
folder and file templates, see exactly what they produce before saving, and
have them apply to future imports only. Sonarr and Radarr clients also read and
write `config/naming`.

## Decisions

### 1. Naming is a media-module scheme; the host owns storage and the seam

Each media module exports a `NamingScheme` (`solarr.media.MOVIE_NAMING`,
`TV_NAMING`): the fields it declares (`NamingField`: key, role
`folder|file|choice`, default, accepted `TokenRule`s or choices), a
`problems(values)` validator, `examples(values)` and
`folder_name(values, title, year, identifiers)`. `MovieModule` / `TvModule`
take an optional `naming` mapping (absent = defaults) and render
`import_layout(items)` from it; the method signature is unchanged. The
media-neutral token engine (`solarr.media._naming`) knows grammar, casing,
affixes and sanitization and names no media kind. The host `NamingService`
(`solarr/naming.py`) is handed one scheme per owner, stores values, and asks the
scheme every media question. No `if is_tv:` is added to core; which template a
series uses (standard/daily/anime) is chosen inside the TV module from the
series' declared `preferred_shape`.

### 2. Token grammar and semantics follow upstream

The grammar is upstream `FileNameBuilder.TitleRegex`
(`{prefix Token Name:format suffix}`; prefix from `- ._[(`, suffix from
`- ._)]`, both dropped with an empty value; `{{`/`}}` literal braces). Token
names match ignoring case, spaces and punctuation; an all-lowercase spelling
lowercases the value, all-uppercase uppercases it, and a separator inside the
name (`{Series.Title}`) replaces spaces in the value. `TitleThe`, `CleanTitle`,
`CleanTitleThe`, `TitleYear`, `TitleFirstCharacter`, number padding
(`{season:00}`), `{Air Date}`/`{Air-Date}`, and the six multi-episode styles
(`extend, duplicate, repeat, scene, range, prefixed_range`, applied to the
`S{season}E{episode}` and `{absolute}` runs) are ports of the pinned upstream
source (Sonarr `main`, Radarr `develop`, fetched 2026-09-25).

Supported tokens are those whose data Solarr holds when a name is rendered:

| Field | Tokens |
| --- | --- |
| `movie_folder` | Movie Title, CleanTitle, TitleThe, CleanTitleThe, TitleFirstCharacter; Release Year; ImdbId; TmdbId |
| `movie_file` | the folder tokens plus `Edition Tags` (edition label) and Solarr's `Edition Key` |
| `series_folder` | Series Title variants incl. `TitleYear`/`CleanTitleYear`/`TitleTheYear`/`CleanTitleTheYear`, `Series Year`; TvdbId, TmdbId, ImdbId |
| `season_folder`, `specials_folder` | Series title variants without year; ids; `season` |
| `standard_episode`, `daily_episode`, `anime_episode` | season-folder tokens plus `episode`, `absolute`, `Air Date` |
| `multi_episode_style` | choice of the six styles |

Not offered, and refused: episode titles (no episode title is stored),
quality/media-info/release-group/custom-format/original-name tokens (the
destination is fixed before those facts about the file exist), series-year
tokens outside the series folder (the series record carries no year after add,
so they would silently render empty at import), and truncation formats
(`{Series Title:30}`).

Amended 2026-10-11: the grammar takes Radarr's tag wrapper around any
token, `{imdb-…}`, `{imdbid-…}` and `{edition-…}` (`{imdb-{ImdbId}}` renders
`{imdb-tt0083658}`). As in Radarr's `TitleRegex`, the wrapper is omitted with an
empty value. Other wrappers, such as `{tmdb-{TmdbId}}`, are still refused as
malformed; Radarr writes those braces literally, which Solarr spells
`{{tmdb-{TmdbId}}}`. The grammar is shared, so TV templates (and Sonarr's
compat `config/naming`) accept the wrappers too. This is a declared difference:
Sonarr has no tags and writes the braces literally, so an empty value gives
`{imdb-}` there and nothing in Solarr. A present value renders the same way in
both.

### 3. Validation happens before anything is stored

A template is refused when it is blank; uses a token the field does not
declare (upstream silently renders unknown tokens empty); gives a format to a
non-numeric token; leaves an unmatched brace; contains a character unsafe in a
path segment in its literal text (`\ / : * ? " < > |` or a control character —
so templates cannot create subfolders or traverse, unlike upstream which splits
formats on `/`); misses upstream's requirements (movie folder: a title token;
movie file: a title token and Release Year; series folder: a title token;
season folder: `season`; standard episode: `season` and `episode`; daily:
those or `Air Date`; anime: those or `absolute`); or renders an empty segment
for the built-in sample. Unknown setting keys are refused. A refused save
stores nothing.

### 4. Sanitization

Each token value is cleaned before it meets separators and affixes: unsafe
characters are removed, a run of them joining two word characters becomes a
space (`AC/DC` → `AC DC`, as Solarr always spelled it), whitespace collapses.
The whole segment then goes through the unchanged `safe_segment`. The result
for the default templates equals the pre-configuration names except for
unsafe characters directly beside punctuation (`What?!` is now `What!`, was
`What !`), which now match upstream's per-token cleaning.

### 5. Defaults preserve existing names; migration stores nothing

Migration `0023_naming_settings` creates `naming_settings(owner, setting_key,
value)` and inserts no rows. A setting with no row uses its module default:
`{Movie Title}{ (Release Year)}` / `{Movie Title}{ (Release Year)}{ - Edition
Key}`; `{Series Title}{ (Series Year)}`, `Season {season:00}` (season and
specials), `{Series Title} - S{season:00}E{episode:00}` for all three episode
formats, style `repeat`. These reproduce the previous names byte for byte
(the pre-existing `test_media_naming.py` is unchanged and passes), including
the TV library-root fallback folder `Title` (no year in the record). A saved
owner stores its full value set; stored keys a scheme stops declaring are
ignored on read.

### 6. What saving affects

- New targets: the add path (native discovery and the compat add) files the
  target under `root / folder_name(metadata)`.
- Imports: the layout is re-rendered from current settings **at import time**
  (upstream renames at import, not grab), so a transfer grabbed before a save
  imports under the saved naming. If the target's items can no longer be named
  the stored grab-time layout is used.
- A target's recorded folder is never changed, and no existing file is moved or
  renamed; adopting new names for existing files is ADR-0052.
- Upgrades (integration review, 2026-09-26): before this decision an upgrade replaced
  the file at the same path. When an import now records a new path for an item
  whose previously recorded file is at a different path, the host removes that
  superseded file after recording the new one, so it is neither left on disk
  untracked nor undeletable through Solarr. Only a path the host itself had
  recorded for that target is considered, only once no record of any target
  still names it (the other episodes of a multi-episode file keep it), and only
  through ADR-0045's authorized unlink (root and target containment, no
  symlinked component, regular file). This is part of upgrade replacement, not
  a removal request, so ADR-0045's `delete_files` opt-in does not gate it. A
  refused or failed removal leaves the file, is logged, and is appended to the
  acquisition message (`import complete; superseded file … was not removed:
  …`); the import still stands with the new file recorded.
- Collisions: an import whose destination is already the recorded file of a
  *different item of the same target* fails naming that item (e.g. a movie
  template without an edition token, or two same-day daily episodes). The
  existing other-target guard is unchanged.

### 7. Native and compatibility contracts

Native: `GET /api/v1/naming` (all schemes: fields with value/default/tokens/
choices, and examples), `POST /api/v1/naming/{owner}/preview` (merged values,
per-field problems, examples — empty when any problem), `PUT
/api/v1/naming/{owner}` (`{"values": {...}}`, omitted settings keep their
value; 422 naming every refused field; 404 for an unknown owner). Examples are
exact sanitized paths relative to the root folder, rendered through the same
`folder_name` + `import_layout` an add and import take, with the `.mkv`
extension an import would append for that sample.

Compat (`/sonarr` → owner `tv`, `/radarr` → owner `movie`): `GET
config/naming`, `GET config/naming/{id}` (any integer id), `PUT
config/naming/{id}` answering `202` with the stored resource, and `GET
config/naming/examples` (query formats honored only with a non-zero `id`, as
upstream). The resource is upstream's property set and order with `id: 1`
last. Sonarr's `multiEpisodeStyle` integers map to the six styles in upstream
order. Declared deviations, each refused with upstream's validation-failure
shape rather than stored and ignored: `renameEpisodes`/`renameMovies` must be
`true` (Solarr always renames); `replaceIllegalCharacters` must be `false` and
the colon format `0`/`"delete"` (Solarr removes unsafe characters); a custom
colon replacement is refused; every Decision 3 refusal applies (so upstream
defaults such as `{Quality Full}` or `{Episode Title}` are refused). An omitted
property keeps its stored value (surface convention). Examples are Solarr's
own sample titles, file names without extension like upstream's; all examples
are `null` when any setting is refused.

### 8. Upstream database import adopts naming (2026-10-11)

`solarr import sonarr|radarr` reads the source's `NamingConfig` row (columns
are the `config/naming` properties in PascalCase; Radarr's rename switch is read
from `RenameMovies` or `RenameEpisodes`) and stores it as the `tv`/`movie`
settings through the same Decision 7 property mapping
(`compat.naming_config.adopt`), so files imported after the import are named
the way upstream named the library. A source without the table or row leaves the
settings unchanged. Unlike the compat `PUT`, nothing here is refused, because
one unsupported setting must not fail a library import. Each loss is a `naming`
note in the import report instead:

- Switches Solarr has no second behavior for (`rename*` off,
  `replaceIllegalCharacters` on, a colon format other than delete (named by its
  enum member), an unknown `multiEpisodeStyle`) are noted; Solarr's fixed
  behavior stays.
- A format the field refuses is reduced to what Solarr renders:
  - A literal wrapper Radarr has no tag for (`{tmdb-{TmdbId}}`) is respelled
    with escaped braces, which renders identically.
  - An unsupported token is replaced by a substitute where one exists.
    Radarr's `{Movie TitleYear}` becomes `{Movie Title}{ (Release Year)}`, which
    is optional like Solarr's default. Sonarr's `{Series TitleYear}` family in an
    episode file becomes the year-less title, because a series record carries no
    year at import time; folders keep the year. A substitute keeps the
    original's case, in-name separator (applied to its own affixes too) and
    affixes: `{Series.CleanTitleYear}` becomes `{Series.CleanTitle}`.
  - Otherwise the token is dropped. A literal `[...]`/`(...)` group goes with it
    when no renderable token is left inside, so `[{MediaInfo VideoBitDepth}bit]`
    leaves no `[bit]` and `[{Quality Title} {TvdbId}]` becomes `[{TvdbId}]`.
  - Only the separators a removal strands are tidied. Between remaining parts,
    one of the two runs around the removal is kept: one containing a non-space
    separator before a bare space, else the longer, else the one before
    (`{Series Title} ({Series Year}) - S…` keeps ` - `). At a
    template or bracket edge the run is removed. Edges no removal touched keep
    their characters.

  The note lists every dropped or substituted token and the stored template.
  This stores only renderable tokens, so Rejected alternative 3 still holds:
  the preview never promises a token it renders empty.
- A format still refused after reduction keeps Solarr's current value, and the
  note gives the reason.

A re-import adopts upstream's naming again, overriding native edits made since,
like every other reconciled record. Each setting it replaces that had been saved
in Solarr with a different value is noted. TRaSH's Radarr formats are adopted
with their `{imdb-…}`/`{edition-…}` tags and `{tmdb-…}` wrapper, minus quality,
media-info, custom-format and release-group tokens. TRaSH's anime format, which named
`Black Clover (2017) - S02E01 - 171 - The Battle Begins [CR WEBDL-1080p][8bit][AVC][AAC 2.0][JA]-Erai-raws.mkv`,
is stored as `{Series Title} - S{season:00}E{episode:00} - {absolute:000}`. The
next episode imports as `Black Clover - S02E02 - 172.mkv`. Not rendered:
`{Series TitleYear}`'s year, `{Episode CleanTitle}`, `{Custom Formats}`,
`{Quality Full}`, `{MediaInfo VideoDynamicRangeType}`,
`{MediaInfo VideoBitDepth}`, `{MediaInfo VideoCodec}`, `{MediaInfo AudioCodec}`,
`{MediaInfo AudioChannels}`, `{MediaInfo AudioLanguages}` and
`{Release Group}`. The absolute number is rendered. These are the Decision 3
token limits, and the name is fixed before the file's facts are known.
Rendering them would need episode titles and media info at import time.

### 9. File facts, episode titles and upstream's character replacement (2026-10-19)

Amends Decisions 2, 3, 7 and 8. Decision 6 re-renders the layout at import, so
the facts Decision 3 said were unknown are known when a name is rendered: the
release that was chosen, its quality and revision, and the profile's formats.

- **Seam.** `import_layout(items, file=None)` takes an optional `FileFacts`
  (`solarr.media._naming`, media-neutral): the quality definition's title,
  revision version and real count, the release title, its release group and
  the names of matched custom formats marked *include when renaming*. The host
  builds it from the same three stored facts everywhere (quality id, revision,
  release title): at grab and import from the acquisition's release, for
  organize from the item's recorded `ItemFile`, and for a manual
  import from the reviewed file's parse. Without facts the file tokens render
  empty, as upstream renders them for a file it has not seen.
- **Tokens added**, with upstream's meanings (Sonarr `FileNameBuilder`, Radarr
  likewise): `Quality Full` (`Title Proper REAL`, collapsed), `Quality Title`,
  `Quality Proper` (`Proper` when the revision version exceeds 1; Sonarr's
  `v2` for an absolute-numbered series), `Quality Real` (`REAL`),
  `Release Group` (with neither prefix nor suffix and no group it renders
  `Solarr`, as upstream renders its application name; `{-Release Group}` renders
  nothing) and `Custom Formats` (matched *include when renaming* names, space
  separated), in every movie and episode file template. TV adds
  `Episode Title` (`+`-joined) and `Episode CleanTitle` (`and`-joined) from the
  episode titles metadata supplies, with upstream's multi-part `(1)`/`(2)`
  cleanup and its truncation to keep the file name within 255 bytes, and the
  `Series TitleYear` family in season and episode templates now that the
  series record carries its metadata year. Filters on `Custom Formats`,
  `Custom Format:<name>`, `Original Title`/`Original Filename` and `Release Hash`
  stay refused. MediaInfo tokens were refused until Decision 10.
- **Character replacement.** Each module adds `replace_illegal_characters`
  (`no` default: Decision 4's cleaning, unchanged names) and
  `colon_replacement` (`delete` default, `dash`, `space_dash`,
  `space_dash_space`, `smart`). With `yes`, a token value is cleaned as
  upstream's `CleanFileName`: the colon format first (`smart` turns `: ` into
  ` - ` and other colons into `-`), then `\ /`→`+`, `?`→`!`, `*`→`-`, and `< > | "`
  removed. With `no` the colon format has no effect, as upstream. A custom
  colon replacement stays refused. Declared differences: a token's in-name
  separator (`{Series.Title}`) applies after the cleaning, so `smart` gives
  `The.Show.-.Revisited` where upstream gives `The.Show-.Revisited`; and
  upstream's separator cleanup (repeated separators collapsed, trailing ones
  trimmed) applies only where a token rendered empty, so a name that lost no
  token keeps its own punctuation and Decision 5's defaults stay byte-identical.
- **Compat and adoption.** `replaceIllegalCharacters` and
  `colonReplacementFormat` (Sonarr 0–4, Radarr 0–4 or their names) map to the
  two settings instead of being refused or noted; only Sonarr's custom format
  (5) is still refused/noted. Adoption keeps every token above, and
  `{Series TitleYear}` is no longer substituted in episode files.


1. **Templates in core with per-kind format strings** — rejected again for the
   reason ADR-0021 gave: an `if is_tv:` wearing a template.
2. **Render at grab time only** (the stored `layout`). Simpler, but a save
   between grab and import would name that import with superseded settings.
3. **Accept unknown tokens and render them empty**, as upstream does. The
   acceptance requires refusal before save, and a preview that silently drops
   a token misleads.
4. **Allow `/` in file formats to create subfolders.** Upstream allows it; it
   widens the path surface (traversal, collisions with season folders) for a
   need no Solarr user has reported.
5. **Store and echo upstream switches Solarr ignores.** A client would read
   back a setting that has no effect.

### 10. MediaInfo tokens (2026-11-03)

Amends Decisions 3, 8 and 9. [ADR-0070](0070-probed-media-facts.md) gave the
tokens a source, so they render with upstream's meanings (Sonarr and Radarr
`develop`, `FileNameBuilder.AddMediaInfoTokens`, `GetLanguagesToken`,
`MediaInfoFormatter`).

- **Tokens added** to every episode and movie file template: `MediaInfo Video`,
  `VideoCodec`, `VideoBitDepth`, `Audio`, `AudioCodec`, `AudioChannels`,
  `AudioLanguages`, `AudioLanguagesAll`, `SubtitleLanguages`,
  `SubtitleLanguagesAll`, `Simple`, `Full`, `VideoDynamicRange` and
  `VideoDynamicRangeType`. Only Radarr has `MediaInfo 3D`, so only movie file
  templates accept it, and only Sonarr names VVC. The language tokens and
  `Full` take upstream's filter (`{MediaInfo AudioLanguages:EN+JA}`,
  `:-EN`, trailing `+` for `--`). The formatter moved beside the facts in
  `solarr.media_info`, so a file's name and its compat `mediaInfo` agree.
- **Seam.** `FileFacts.media` carries the `MediaFacts` a name is rendered from.
  Without it the tokens render empty, as upstream's do for a file with no media
  info. Literal text stays, so `[{MediaInfo VideoBitDepth}bit]` is `[bit]` then.
- **Where the facts come from.** Upstream reads a file as it imports it. Solarr
  does too, but before the transfer's lock and the host write (ADR-0070 rejects
  analysing inside it):
  - A completed download reads the video it will place, or each video of a
    pack. A pack starts no new read after 300 seconds, so one slow final read
    can take it to about ten minutes, and the monitor's other imports wait. What
    is left unread, or unreadable, is named with empty tokens: a name never
    fails an import. A shutdown mid-read leaves the transfer grabbed instead.
  - A reviewed import reads the file when previewed and when run, and hands the
    reading to its check under the write. A folder scan reads no contents
    (ADR-0047 Decision 2), so its destinations state no media facts; selecting
    a file previews the real name.
  - Organize uses the stored reading. While one is still to come, a name that
    states media facts is blocked with the reason, since renaming would strip
    the facts only to restore them. That includes a file just renamed, until
    the worker reads it at its new path. With analysis off or no ffprobe, tokens
    render empty, as upstream.
- **Cost.** A reviewed import reads a file only for a name that depends on what
  is in it, found by rendering the name with and without a stand-in reading. A
  completed-download import reads every file (ADR-0070 Decision 8). The worker
  still reads the placed file. The source reading is not stored, because its path is about to change.
- **Adoption.** A re-import keeps these tokens with no lost-token note. Sonarr's
  `{MediaInfo 3D}` is still dropped, since Sonarr renders nothing for it.
- **Declared difference.** A language neither the parser's ISO table nor
  upstream's bibliographic map names stays as the file states it, where
  upstream's `CultureInfo` knows every ISO language.

Rejected: importing first and renaming once the worker has read the file. A
name would change after import, and every media server and client that saw the
first name would have to catch up.

### 11. Audiobook folders state the ASIN (2026-12-29)

Amends Decision 5 for audiobooks (#102). Audiobookshelf takes a book's ASIN
from its folder name where it stands as ` [ASIN]`, and Cleanup matches by that
ASIN. `book_folder` and `series_book_folder` therefore end in `{ [Asin]}` by default,
which renders nothing for a book without one.

- **Last in the name.** Audiobookshelf 3.0.1 takes the ASIN off first and then
  reads narrators only from braces that end the name (`getASIN`, `getNarrator`
  in `server/utils/scandir.js`), so both are read.
- **A folder that is taken** gets ` [ASIN]` where its template states none, and
  then ` [region-ASIN]`, as one ASIN can be sold in several regions. Before,
  only ` [region-ASIN]` was added, which Audiobookshelf does not read. In that
  second form it reads the ASIN but not the narrators, as the braces no longer
  end the name.
- **Nothing moves.** By Decision 6 a recorded folder never changes, for an
  import, an upgrade or Organize. A saved owner stores its full set, so it keeps
  its templates; no migration rewrites them, since a saved value equal to the old
  default cannot be told from a choice.

Rejected: writing the ASIN to a metadata file beside the book, which gives
Solarr a file to own, and to keep in step with what Audiobookshelf writes there.

## Verification

`tests/test_media_naming.py` (unchanged defaults), `tests/test_media_naming_templates.py`
(multi-episode styles, daily/anime/specials selection, token case/separator/
affixes, unicode and unsafe titles, editions, refusals),
`tests/test_naming_file_tokens.py` (Decision 9: file tokens, episode titles and
truncation, character replacement, naming facts, the 0044 backfill),
`tests/test_naming_settings.py` (native preview/save/refusal, restart,
add+import equivalence to the preview, grab-before-save, saving moves nothing,
sibling collision), `tests/test_compat_naming_config.py` (both surfaces,
property set/order vs pinned OpenAPI, 202 write, refusals, examples).
