# Audiobook Acquisition, Notifications & Audiobookshelf (Plan 4 of 4) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A monitored audiobook is found on the user's indexers, downloaded, checked against the recording that was added, imported and upgraded without a person; its import is announced; and Cleanup can review it with Audiobookshelf's listening history.

**Architecture:** A pure name reader states what a release name says, and `AudiobookModule` decides which book that is by looking its own titles and authors up in the name. Automatic grabs need every word of the name explained; a person may overrule. What a name cannot prove is checked at import from the probe, through one new optional module protocol that keeps core media-blind. Audiobookshelf is a read-only `MediaServer` plugin beside Jellyfin.

**Tech Stack:** Python 3.12, FastAPI, SQLite + Alembic, ffprobe, pytest, ty, Ruff; `solarr-plugin-api`, `solarr-sdk-python`, `solarr-cli`; React 19, TypeScript, Lingui, Vite+.

**Spec:** `docs/superpowers/specs/2026-12-27-audiobook-support-design.md` (§2 edition matching, §5 categories, §6 regrading, §7 plugin API)

**PR split (mandatory):** two sequential PRs from `main`.
- **PR 4A (Tasks 1–6, 12–14, then 7):** acquisition. Audiobooks stay opted out until Task 12, after matching, indexers and import checks exist; from then on they are a setting that starts off.
- **PR 4B (Tasks 8–11):** notifications, Audiobookshelf, Cleanup.

## Global Constraints

- **No media-type branch in core** (`tests/test_architecture.py`). Core learns of audiobooks only through module protocols, `MediaTypeDescriptor` and plugin manifests.
- **Films and series do not change.** Every edit to `acquisition_judging.py`, `acquisition_import.py`, `rss_sync.py`, `_newznab.py` and `cleanup.py` keeps their results. New rules in core apply only to a module that implements the new protocol. Existing tests change only where a task names them. Two intended exceptions: a search that no indexer serves for its kind says so (Task 3), and a Sonarr or Radarr client can no longer remove a download that is not in its own queue (Task 6).
- **An automatic import replaces files only on evidence.** Without a complete, readable, matching set of files, what is present stays.
- **A name that contradicts the edition is refused outright** (abridged for unabridged, another narrator, another language). **A name that omits a fact is accepted** and checked at import.
- **Plugin purity:** `solarr-plugin-api` gains no dependency; contract stays version 1 and additive; `src/solarr/builtins/*` never import `solarr`.
- **Audiobooks are off until someone switches them on** (Task 12). Off, the native API and the web app look as they did with films and series only, and nothing is lost.
- **Compat isolation (ADR-0090):** nothing about audiobooks reaches `/sonarr/api/v3`, `/radarr/api/v3` or a Sonarr/Radarr-shaped webhook.
- **Provisioned indexers stay opted out of `3030`** until a person sets their audiobook categories; a sync never resets that choice.
- **Audiobookshelf is read only** (`GET` only), and anything not known for certain is unknown, never "not listened to".
- `MEDIA_INFO_REVISION` stays `2`. Migrations are idempotent and qualified on a private copy of the snapshot.
- Short UI messages; detail goes to the log at info level. Text in issues, PRs and fixtures holds no instance data.
- `openapi.json`, `solarr-sdk-python`, `solarr-cli`, `frontend/src/api/generated/` and Lingui catalogs are regenerated in the task that changes them.
- **Checks per task:** the named tests, `uv run ty check`, `uv run ruff check`, `uv run ruff format --check .`. **Per PR:** `uv run pytest` in the foreground, `./node_modules/.bin/vp -C frontend run check|test|build`, `tools/ui_verify.py` for the changed features and `manual-import`.

## Review Focus

1. **A sequel, bundle or namesake is taken for the book** ("Dune Messiah", "Dune: Messiah", "Dune 1-6", the film "Dune 2021 1080p") → refused or unread, never grabbed unasked. `test_automatic_grab_needs_every_word_explained`, `test_uncategorised_film_names_are_never_read_as_audiobooks` (Tasks 1, 2).
2. **A download lacks a chapter, or holds two books, and its length is still plausible** → nothing is placed, present files untouched. `test_gap_duplicate_or_second_book_is_never_one_complete_book` (Task 4).
3. **ffprobe fails or is missing while a better file is present** → the present file stays and the person is told why. `test_unread_files_never_replace_present_ones` (Task 5).
4. **A release is worse than its name**, alone or with a second one like it → fetched once, and the two never take turns. `test_two_mislabelled_releases_do_not_alternate`, `test_mislabelled_release_is_not_grabbed_again_after_an_upgrade` (Tasks 5, 6).
5. **A book was finished, then its progress was reset, its account disabled or deleted, or the item added anew** → still counted as listened to. `test_reset_disabled_and_readded_history_still_counts` (Task 9).

## Files

| File | Responsibility |
| --- | --- |
| `src/solarr/media/_audiobook_names.py` (new) | Pure reading of a release name: format, bitrate, language, abridgement, narrator, revision, group, words |
| `src/solarr/media/audiobook.py` | Reader delegates to it; lookup of books in a name; claim rules; release date gate; import verification; cleanup descriptors |
| `src/solarr/media/{claims,__init__}.py` | `ImportVerifyingModule`, `UnitVerdict` |
| `src/solarr/builtins/_audible.py`, `src/solarr/library_writes.py` | A book's subtitle as an alternate title, kept as an alias |
| `src/solarr/quality.py` | Default audiobook profile allows `unknown`, ranked lowest; grading by codec before suffix |
| `src/solarr/acquisition_import.py` | Settle and verify a unit from its probe before placing it; publish it through the journal |
| `src/solarr/{acquisition_judging,acquisition,search_verdict,search_sweep,rss_sync,indexers,plugin_runtime,plugin_results,api}.py` | Re-grab guard, indexers that do not search a kind and how that is said, a feed per quality domain, opt-in |
| `packages/plugin-api/.../{indexer,notifier,media_server}.py` | Additive contract |
| `src/solarr/builtins/_newznab.py`, `src/solarr/{provisioning,compat/indexers}.py`, migration `0066_audiobook_indexer_categories.py` (new) | Audiobook categories per indexer |
| `src/solarr/import_notifications.py` (new), `src/solarr/{notifications,compat/import_events,compat/webhook}.py` | Native import notification and webhook payload |
| `src/solarr/builtins/{audiobookshelf,_audiobookshelf}.py` (new), `pyproject.toml` | Audiobookshelf activity |
| `src/solarr/{cleanup,media/cleanup,media_servers,api_models}.py`, `frontend/src/{features/cleanup-page.tsx,routing/state.ts,api/reads.ts,api/queries.ts,i18n/message-manifest.ts}` | `audiobooks` preset; only kinds the server knows |
| `docs/adr/0092-audiobook-acquisition.md` (new), `docs/state-machines.md`, `docs/adr/0091-*.md`, `docs/{plugins,setup,connecting-apps}.md`, `docs/changelog/*.md` | Decisions, operator docs, changelog |

---

### Task 1 (PR 4A): Read an audiobook release name

**Files:**
- Create: `src/solarr/media/_audiobook_names.py`, `tests/test_audiobook_names.py`
- Modify: `src/solarr/media/audiobook.py` (`AudiobookReading`, `AudiobookReleaseReader`), `src/solarr/quality.py`, `tests/test_quality.py`

**Interfaces — Produces:**
```python
@dataclass(frozen=True, slots=True)
class NameWord:
    text: str           # normalize_title form of one word
    explained: bool     # format, bitrate, language, year, noise, group …

@dataclass(frozen=True, slots=True)
class ReleaseName:
    words: tuple[NameWord, ...]
    quality: str                # an AUDIOBOOK_DEFINITIONS id, "unknown" when unstated
    revision: Revision
    languages: tuple[Language, ...]
    abridged: bool | None
    narrators: tuple[str, ...]  # only what "read by" / "narrated by" states
    year: int | None
    asin: str | None
    isbn: str | None
    group: str | None

def read_release_name(name: str) -> ReleaseName | None
```
`AudiobookReading` gains `name: ReleaseName | None = None`; path readings leave it `None`. `parse_title`, `parse_candidates`, `parse_with_context` and `release_group` use `read_release_name`; `fallback_candidates` stays empty.

- [ ] **Step 1: Failing tests** in `tests/test_audiobook_names.py`, table-driven:
  - `test_reads_what_tracker_names_state`:

    | Name | quality | other |
    | --- | --- | --- |
    | `Dune by Frank Herbert [ENG / M4B] [VIP]` | `m4b-standard` | English |
    | `Frank Herbert - Dune (Unabridged) [MP3] [64 Kbps]` | `mp3-low` | `abridged is False` |
    | `Dune by Frank Herbert [M4B] [128 Kbps]` | `m4b-high` | |
    | `Frank.Herbert.Dune.2007.MP3.192kbps.READ.BY.Scott.Brick-GRP` | `mp3-high` | year 2007, narrator Scott Brick, group GRP |
    | `Frank Herbert - Dune FLAC PROPER` | `flac` | revision version 2 |
    | `Dune by Frank Herbert` | `unknown` | |
    | `Dune by Frank Herbert [GER / MP3]` | `mp3-standard` | German |
    | `Dune (Abridged) by Frank Herbert [M4A]` | `aac-standard` | `abridged is True` |

  - `test_uncategorised_film_names_are_never_read_as_audiobooks`: `None` for `Dune.2021.1080p.BluRay.x264-GRP`, `Dune Part Two 2024 2160p WEB-DL`, `Dune.S01E01.720p`, `Dune.2021.mkv`.
  - `test_ebook_only_names_have_no_reading`: `None` for `City of Bones by Cassandra Clare [ENG / epub]`, `The Great Gatsby by F. Scott Fitzgerald [azw3]`, and one name each for `mobi`, `pdf`, `cbz`, `cbr`, `kfx`, `fb2`, `djvu` and `lit`; a reading for `… [ENG / epub m4b]`, and for `[MP3 / CBR]`, where `cbr` is a bitrate mode.
  - `test_words_keep_what_no_rule_explains`: the unexplained words of `Dune Messiah by Frank Herbert [ENG / M4B]` are `dune messiah frank herbert`; of `Dune 1-6 by Frank Herbert [MP3]` include `1` and `6`.
  - `test_technical_words_are_explained`: nothing but title and author is left of `Frank Herbert - Dune (Unabridged) [M4B] [128 kbps] [21h 4m]`, `Dune by Frank Herbert [ENG / M4B / Audible / 44kHz / Stereo / VBR]` and `The Stand Complete and Unabridged by Stephen King [M4B]` (`the stand stephen king`).
  - `test_a_group_follows_a_technical_word`: `…M4B-GRP` has the group `GRP`; `Frank Herbert - Dune-Messiah` has none, and `messiah` stays unexplained.
  - `test_path_readings_are_unchanged` in `tests/test_audiobook_module.py`.
- [ ] **Step 2: RED** — `uv run pytest tests/test_audiobook_names.py -n0`; expect an import error.
- [ ] **Step 3: Implement.** Bitrate thresholds are `grade_audio_facts`'s (96, 192 and 128 kbps); `mp3` without a bitrate is `mp3-standard`, `m4b` without one `m4b-standard`. Extract those thresholds from `grade_audio_facts` into one shared function in `quality.py` rather than repeating them. Words split on spaces and punctuation; a run of single letters is one word (`J.R.R.`, `J R R` and `JRR` are `jrr`). Explained words are named frozensets: formats, bitrates and sample rates, channel and rate modes, durations (`21h 4m`, `21:04:00`), sizes, `audiobook`, `audio book`, `unabridged`, `abridged`, `retail`, `audible`, `vip`, `freeleech`, `complete`, `chapterized`, `read by`, `narrated by`, `by`, `a`, `an`, `the`, `and`, `of`. A trailing `-GROUP` is a group only directly after a technical word or a stated narrator. Any other number stays unexplained. `complete` next to a number or a plural (`Complete Saga`, `Complete Books 1-6`) explains nothing beside itself.
- [ ] **Step 4:** Give `DEFAULT_AUDIOBOOK_PROFILE` every definition, `unknown` lowest; replace the two assertions at `tests/test_quality.py:475` that pin its absence with `test_default_audiobook_profile_ranks_unknown_lowest`. The `any-audiobook` starting point in `frontend/src/features/profile-starts.ts` gains `unknown` too. Saved profiles are untouched, with a test.
- [ ] **Step 5: GREEN**, then commit `feat(media): read audiobook release names`.

---

### Task 2 (PR 4A): Decide which book a release is, and whether to take it unasked

**Files:** Modify `src/solarr/media/audiobook.py`, `src/solarr/builtins/_audible.py`, `src/solarr/{library_writes,storage/database}.py`, `tests/test_audiobook_module.py`, `tests/test_audible_provider.py`, `tests/test_audiobook_host.py`; create `tests/test_audiobook_matching.py`.

**Interfaces**
- Consumes: Task 1's `ReleaseName`; `ClaimScopedModule`, `WantedScopedModule` (`media/claims.py`), `AvailabilityGatedModule` (`media/availability.py`).
- Produces: `AudiobookModule` implements all three with their signatures. The Audible provider returns `"<title>: <subtitle>"` in `MetadataResult.alternate_titles`; `LibraryStore` fills a book's aliases from its stored metadata's alternate titles, for which it passes `()` today, and a refresh replaces the cached record.

**Rules (the decision this task carries)**
- *Finding a book:* a title binding (title, alias, title before `:` or `(`, title without a leading "The") matches when its words appear in the name as a run. Titles are found through an index from a binding's first word, so an RSS name does not visit every book. The path fallback of `possible_targets` runs only for a value with an audio suffix.
- *Discovered* (no scope): the title and every author word of two or more letters for at least one author, or an equal ASIN. When several books match, only those with the longest binding remain, and then those the name does not contradict.
- *Scoped:* the title or an ASIN is enough for a claim.
- *Mismatch* (nobody can grab it for this book): an ASIN of another recording in the library; `abridged` stated against the edition's; stated narrators sharing none with the edition's; a stated language other than the edition's. A fact the edition does not hold contradicts nothing.
- *Refusal* (a person may overrule):
  - no author named — "the name does not say who wrote it";
  - words left over — "the name also says: messiah". Left over are unexplained words that are not the matched binding, the author, known narrators, series, or release year. `book`, `vol`, `volume` and `part` are explained only beside the book's own series position, compared as a number (`01` is `1`); any other position or range is left over. A subtitle is explained only by an alias.
  - an ASIN that is neither this book's nor another's in the library — "the name states another ASIN";
  - the library has another recording of the same title and author that the name does not contradict either — "the library has two recordings of this book; the name does not say which". A recording whose narrators are not known is never contradicted by a stated one. An equal ASIN settles it.
- *Preference:* a stated ASIN, then a stated narrator, then a stated `unabridged`; `claim_pack` is `None`.
- *Released:* a book dated after today is `unreleased` in `wanted_exclusions` and unavailable in `availability`, which RSS and the sweep ask. A book dated today, or not at all, may be fetched. The policy has one stage, so there is nothing to choose: the target page shows its availability editor only for a policy with more than one (Task 7).
- *ISBN:* the catalog stores none (`storage/schema.py`, `_audible.py`), so releases are not matched by it.

- [ ] **Step 1: Failing tests** in `tests/test_audiobook_matching.py`, for a library of *Dune* (Frank Herbert, unabridged, English, Scott Brick, *Dune Chronicles* 1) and *Dune Messiah*:
  - `test_discovered_release_needs_title_and_author_or_asin`: `Dune by Frank Herbert [M4B]` → Dune; `Dune [M4B]` → none; `Dune: House Atreides by Brian Herbert [M4B]` → none.
  - `test_the_longest_title_wins_between_two_books`: `Dune Messiah by Frank Herbert [M4B]` → Dune Messiah alone.
  - `test_automatic_grab_needs_every_word_explained`, with only *Dune* in the library. Refused, naming the word: `Dune Messiah by Frank Herbert [M4B]`, `Dune: Messiah by …`, `Frank Herbert - Dune-Messiah`, `Dune 1-6 by …`, `Dune: Books 1-6 by …`, `Dune Saga Books by …`, `Dune (Dune Chronicles, Book 2) by …`. Accepted: `Frank Herbert - Dune Chronicles 01 - Dune (Unabridged) [MP3] [64 Kbps]`, `Frank Herbert - Dune (Dune Chronicles, Book 1) [M4B]`.
  - `test_known_subtitle_is_accepted_and_another_is_not`: *Atomic Habits* with its Audible subtitle as an alias.
  - `test_explicit_contradictions_are_mismatches`: abridged, `read by Simon Vance`, `[GER / M4B]`; each `None` when the edition lacks that fact.
  - `test_two_recordings_need_the_name_to_choose`: RSS and scoped search agree: a generic name is refused for both; `read by Scott Brick` goes to one, and to neither when both have him or one names no narrator; a stated language settles it when the two differ in it.
  - `test_accents_initials_and_leading_article_match`: `Les Miserables by Victor Hugo` for *Les Misérables*; `Hobbit by J R R Tolkien` and `The Hobbit by JRR Tolkien` for J.R.R. Tolkien.
  - `test_future_book_is_held_back`: yesterday, today, tomorrow and undated, through `wanted_exclusions` and `AvailabilityGate`.
  - `test_film_and_audiobook_dune_each_get_their_own_release` through `ClaimCoordinator` with `MovieModule`, with categories `(2000,)`, `(3030,)` and `()`.
  - `test_audible_subtitle_survives_add_refresh_and_restart` (host).
- [ ] **Step 2: RED** — `uv run pytest tests/test_audiobook_matching.py -n0`.
- [ ] **Step 3: Implement.** Compare words in `normalize_title` form. Path claims (`detail.name is None`) keep today's branch unchanged. Check that `_LOOKUP_GROUPS` returns `subtitle`; add the group that does if not.
- [ ] **Step 4: GREEN** with `tests/test_audiobook_module.py tests/test_audiobook_host.py tests/test_manual_import.py tests/test_manual_import_audiobook.py`, then commit `feat(media): match releases to audiobooks`.

---

### Task 3 (PR 4A): Search indexers for audiobooks

**Files:**
- Modify: `packages/plugin-api/src/solarr_plugin_api/{indexer,__init__}.py`, `src/solarr/builtins/{_newznab,newznab,torznab}.py`, `src/solarr/{indexers,plugin_runtime,plugin_results,provisioning,rss_sync,search_sweep,acquisition_judging,acquisition,search_verdict,api}.py`, `src/solarr/routes/acquisitions.py`, `src/solarr/compat/indexers.py`, `src/solarr/media/audiobook.py`
- Create: `src/solarr/storage/migrations/versions/0066_audiobook_indexer_categories.py`, `tests/test_audiobook_indexers.py`
- Test: `packages/plugin-api/tests/test_contract.py`, `tests/test_builtin_plugin_channel.py`, `tests/test_rss_sync.py`, `tests/test_search_sweep.py`; exact configurations gain `"audiobook_categories": "none"` in `tests/test_prowlarr_sync.py`, `tests/test_server.py`, `tests/test_indexer_categories.py`

**Interfaces — Produces**
```python
SEARCH_KIND_AUDIOBOOK = "audiobook"
IndexerQuery.author: str = ""                       # additive

@runtime_checkable
class KindScopedIndexer(Protocol):                  # optional
    def searches(self, kind: str) -> bool: ...

IndexerService.searches(key: str, kind: str) -> bool
Assessment.ineligible: IneligibleIndexers | None = None   # enum: TAGS, KIND
class NoEligibleIndexers(LookupError): cause: IneligibleIndexers
IndexerRequest.creation_defaults: Mapping[str, str] = field(default_factory=dict[str, str])
```
The Newznab/Torznab adapters gain the field `audiobook_categories` ("Audiobook categories"; blank searches `3030`, `none` never searches).

**Rules**
- *Worker:* `searches` gets a Boolean codec in `plugin_results.py` and, in `plugin_runtime.py`, the answer `True` for an adapter without the method, as `minimum_seeders` answers `0`. A worker failure also reads as `True`: the adapter itself sends no request for a kind that is off.
- *Query:* one, of kind `audiobook`, with `title` and `author`. Its text is the first author and the title before `:` or `(`, or the whole title when nothing precedes them.
- *Direct search:* when every eligible indexer answers `False` for the query's kind, none is called and the assessment is not eligible, with the reason "no indexer searches for this kind of title; set its categories in Settings". A tag exclusion keeps today's text. `acquisition.py` raises `NoEligibleIndexers` and `search_verdict.py` words the cause; the releases route (`src/solarr/routes/acquisitions.py`) answers 404 with `{"code": "no_indexer_for_kind", "message": …}` for `KIND`, the object shape `frontend/src/api/host-error.ts` reads, and today's text for `TAGS`.
- *Sweep:* items whose kind every enabled search indexer declines, there being at least one, are left out before the pass's budget is taken, without a backoff, and counted in its summary line. A host with no indexer at all behaves as today (`tests/test_search_sweep.py:720`).
- *RSS:* one `FeedRequest` per quality domain. The video request is exactly today's, whatever the library holds. Another domain is asked only when an enabled kind of it has a title. The adapter answers a request that names only audiobook categories with its audiobook categories, or not at all when they are `none`; any other request reads as today. Each request has its own page, so books never displace films. Only the video request's outcome is recorded for the indexer's back-off; the other is made after it succeeded, and its failure is logged. An indexer that declines the kind is not asked.
- *Provisioned indexers:* `audiobook_categories` is in `INEXPRESSIBLE` and never in a translated update. `creation_defaults` (`none`) is merged at the start of `provision`, before the probe. Migration 0066 finds rows as 0043 does, by joining `compat_indexer_resources`.

- [ ] **Step 1: Failing tests** (`tests/test_audiobook_indexers.py`)
  - `test_audiobook_kind_is_searched_in_its_own_categories`: blank → `cat=3030`; `3030,3040` → both; `none` → no request, `searches("audiobook") is False`.
  - `test_searches_crosses_a_real_worker`: an external adapter in a worker process that answers `False`; one without the method; one whose worker died.
  - `test_audiobook_feed_is_a_request_of_its_own`: blank, `none` and stated categories; the video request of `tests/test_indexer_categories.py` unchanged.
  - `test_rss_video_request_is_the_same_for_every_library`: empty, films only (with an anime film in `5070`), series only, mixed. Books add a second request; a full page of books costs no film its grab. A failed or opted-out audiobook request leaves the indexer's back-off as the video request set it.
  - `test_sync_keeps_audiobook_categories` on both surfaces: create → `none`; edit to `3030`; sync; restart → `3030`.
  - `test_0066_opts_provisioned_indexers_out`: joined rows gain `none`, also without provenance; hand-added rows and stated values are unchanged; running twice changes nothing; downgrade removes the field.
  - `test_no_indexer_for_the_kind_is_said`: as the HTTP answer of the releases route and as a search's outcome, apart from no indexer at all, a tag exclusion and an outage.
  - `test_books_no_indexer_searches_do_not_use_up_a_sweep`: a full budget of books before a due film.
- [ ] **Step 2: RED**, then **Step 3: implement**.
- [ ] **Step 4: GREEN** with the files named above and `tests/test_plugin_channel.py tests/test_newznab_tv_search.py tests/test_torznab_minimum_seeders.py`, then commit `feat(indexers): search audiobook categories`.

---

### Task 4 (PR 4A): Say whether a download is this book, whole

**Files:** Modify `src/solarr/media/{claims,__init__,audiobook}.py`, `src/solarr/{quality,media_info}.py`, `tests/test_quality.py`, `tests/test_media_info.py`; create `tests/test_audiobook_verification.py`. No core import code changes here.

**Interfaces — Produces** (`media/claims.py`)
```python
@dataclass(frozen=True, slots=True)
class UnitVerdict:
    quality: str | None = None  # what the files are; None keeps the release's
    refusal: str | None = None  # why they are not the requested item's
    unproven: str | None = None  # what could not be read, so nothing may be replaced


@runtime_checkable
class ImportVerifyingModule(Protocol):
    def settle_units(
        self, items: tuple[MediaItem, ...], files: Sequence[Path], facts: Mapping[Path, MediaFacts]
    ) -> tuple[ImportUnit, ...]: ...
    def verify_unit(
        self,
        items: tuple[MediaItem, ...],
        unit: ImportUnit,
        facts: Mapping[Path, MediaFacts],
        release_quality: str | None,
    ) -> UnitVerdict: ...
```

**Rules for `settle_units`** (after probing; today `classify_transfer` calls `01, 03`, `Book A, Book B` and `Volume 1, Volume 2` complete)
- Group with `group_manual_files`, whose rules already tell one book from several. Volume folders are never one book.
- A unit of several files needs one numbering, from disc and track tags or else from disc folders and file names, a disc folder overruling a disc tag as `order_unit_parts` has it. It is unique, starts at 0 or 1 and has no gap, either within each disc or running on across discs; the discs have no gap either. It gives the order.
- A stated total must be met, for one file too: tracks (`3/40`, of its disc or of the book), discs (`1/2`), and names such as `Part 1 of 2`. `media_info` keeps `tracktotal`, `totaltracks`, `disctotal` and `totaldiscs` as `track_total` and `disc_total`.
- Two books: differing ASIN tags; album tags that differ in more than a disc, part or volume number; files in two folders that are not disc folders.
- Several groups in one folder become one unit only when their names are alike but for a part number, as numbered `.m4b` parts are, and they pass the rules above and the runtime.
- Files numbered but each titled differently are chapters only when they share an album tag or the runtime agrees.
- A failed rule makes the unit `AMBIGUOUS` with its reason ("chapter 2 is missing", "it may hold more than one book"). A rule that could not be decided because a part has no facts makes it `INCOMPLETE`, "2 of 40 files could not be read".

**Rules for `verify_unit`**
- *Unproven* comes first: a part without facts or with no duration. Runtime then says nothing and is not checked.
- *Runtime:* the parts' durations together against the edition's `runtime_minutes`. Under 90 % → "it runs 5 h 10 min, the book 21 h 4 min; it may be abridged or incomplete"; over 110 % → "… it may be another recording or hold more than this book". An edition runtime that is absent or `0` is unknown, and the check is skipped. A limit only refuses; passing it proves nothing about a missing chapter.
- *ASIN:* a tag of another recording in the library refuses. An unknown other ASIN refuses unless the runtime is within 1 %, since one recording has a different ASIN in each marketplace.
- *Language:* audio tracks that all state one language other than the edition's refuse, compared as `formats.py` reads languages (`eng` is English; `ger` and `deu` are German); empty and `und` state nothing. *Abridgement:* an album or title tag that says abridged refuses for an unabridged edition.
- *Quality:* the lowest of the parts by `grade_audio_facts`, which now goes by codec first: MP3 inside `.flac` or `.m4b` is MP3, and `.m4b` still tells AAC in a book file from `.m4a`. Without a probe the suffix decides, and only when the release's quality is `None` or `unknown`.

- [ ] **Step 1: Failing tests** in `tests/test_audiobook_verification.py`:
  - `test_gap_duplicate_or_second_book_is_never_one_complete_book`: `01, 03`; 39 of 40 with a stated total; `Dune - Part 1 of 2.m4b` alone; one file tagged disc 1 of 2; disc 1 and 3; a duplicate number; `Book A, Book B`; `Book A/01, Book B/02`; two volume folders; two album tags; each with a runtime inside the limits, and with an unknown one.
  - `test_real_layouts_are_one_book_in_order`: forty chapters; two discs numbered anew and numbered on; disc folders over wrong disc tags; albums "Dune - Part 1" and "Dune - Part 2"; numbered `.m4b` parts; titled chapters ordered by their track tags (`Epilogue`, `Prologue`).
  - `test_runtime_limits`: 89, 90, 110 and 111 %; edition runtime `None` and `0`; a part of 0 seconds is unproven.
  - `test_asin_language_and_abridgement_of_the_files`: library ASIN at equal runtime refused; unknown ASIN at 0.5 % accepted and at 2 % refused; `deu` and `ger` against German and English, `eng` against English, `und`; an album "Dune (Abridged)".
  - `test_quality_goes_by_codec_and_the_lowest_part` (also in `tests/test_quality.py` for a renamed MP3 and for AAC as `.m4a` and `.m4b`).
  - `test_totals_are_read_by_the_probe` in `tests/test_media_info.py`; stored readings without them still load.
  - `test_without_a_probe_the_name_decides`: `m4b-high` kept, `unknown` graded by suffix, `unproven` set.
- [ ] **Step 2: RED → Step 3: implement → Step 4: GREEN** with `tests/test_manual_import_audiobook.py tests/test_audiobook_module.py`; manual grouping does not change. Commit `feat(media): tell whether files are the whole book`.

---

### Task 5 (PR 4A): Import only what was proven

**Files:** Modify `src/solarr/acquisition_import.py` (`ImportPlacement`), `src/solarr/acquisition_content.py`; create `tests/test_audiobook_import.py`.

**Interfaces — Consumes:** Task 4's protocol. For a module without it every path below stays as it is, so `tests/test_multi_file_import.py` passes unedited.

**Order in `_import_completed`,** after an open journal entry and `readings.settling` were dealt with, inside the existing exception boundary: files visible → settle → hold what is unread or `INCOMPLETE` → refuse an ambiguous unit → refuse unreadable parts → `verify_unit` → apply the verdict → `_place_and_persist_import`, which receives the settled units instead of classifying again. `_read_sources` still classifies first, only to know what to probe, and swallows what that raises; the visibility check therefore asks `classify_transfer` and `unseen_content` again inside the boundary.

**Rules**
- *A refusal or an ambiguous unit* raises `_ImportRefused`: an automatic grab fails and is blocklisted, a manual one only fails. The ambiguous text ends in "import it with manual import". The transfer's files stay in the client.
- *Verified quality* is stored on the record through `_update` before anything is placed, so `_import_refusals`, the journal and `_record_files` read one value.
- *An automatic grab whose quality is not the one its release name gives* (read from the name each time, since the record's is overwritten) is judged again: a quality the profile does not allow is refused, and a present file is replaced only by a strict improvement in quality, then revision, then score. A present quality the profile does not list is compared by the registry's order (`ranks_below_unlisted`). Equal is refused. Manual grabs keep today's rule.
- *Unproven* with a file present: held, "the files could not be read, so nothing is replaced; check that ffprobe works". It shows among stuck imports, the held item is not searched for again, and removing the download ends it. With nothing present a complete unit is imported by name, and `_check_unit` asks again, under the final host write, that nothing is present. Facts that prove nothing are not kept in `_held_media`, so a repaired ffprobe is asked anew.
- *Unchanged files:* `_check_unit`, which runs after staging and before the first replacement, compares each source's size and modification time with those taken before probing, and the staged file's size with them. A hard link changes only the change time, which is not compared. A difference rolls the unit back and holds; the next poll reads it anew.
- *Publication* always takes the journal, for one file too: it refuses a destination that holds a file Solarr does not know, and recovers after a crash.
- *Item keys* come from the grab. The path is not read again to choose an item, so `Dune.m4b` can be no other item. Only a default edition can exist so far; naming for a second one belongs to the work that adds it.
- *Empty or invisible transfers:* `classify_transfer` raises `TransferNotVisible` for no files, and `unseen_videos` becomes `unseen_content(files, suffixes)`, given the module's suffixes. Both hold and retry, as for films.

- [ ] **Step 1: Failing tests** in `tests/test_audiobook_import.py`, with synthetic files and a stub `read_source`:
  - `test_quality_is_what_the_files_are`: grabbed as `flac` by a profile allowing both, probed as MP3 at 64 kbps → record and item file `mp3-low`.
  - `test_wrong_or_partial_download_never_touches_present_files`: 40 present parts against a 5-hour file, a 39-chapter set and a two-book set → failed, blocklisted, every file and row unchanged, nothing staged.
  - `test_manual_grab_fails_without_a_block`.
  - `test_unread_files_never_replace_present_ones`: no ffprobe, one failed part of 40, a single failed file; and each with nothing present.
  - `test_two_mislabelled_releases_do_not_alternate`: A, then B, then A, both "FLAC" and both MP3 Low → one import and two dispatches to the client. Also over a present M4B High that the profile does not list, and after a restart between storing the quality and importing.
  - `test_disallowed_quality_is_refused_on_a_first_import`.
  - `test_file_changed_after_probing_is_read_again`: swapped before the journal opens and between opening and staging, by copy and by hard link.
  - `test_unproven_import_yields_to_a_file_that_arrived_meanwhile`.
  - `test_repaired_ffprobe_ends_the_hold`: a duration of 0, then a real one, for an unchanged file.
  - `test_unknown_file_at_the_destination_is_kept`, for one file and for several.
  - `test_crash_points`: after the quality is stored, after staging, after replacing one file; each ends with the old book or the new one, whole and recorded.
  - `test_empty_or_partly_visible_transfer_waits_and_is_imported`: no files listed; one of 40 not there yet.
- [ ] **Step 2: RED → Step 3: implement → Step 4: GREEN**, with `tests/test_multi_file_import.py tests/test_pack_import.py tests/test_import_upgrade_guard.py tests/test_import_journal.py tests/test_importers.py`. Remove each guard in turn (settling, unproven, stored quality, strict improvement, stamps) and see its test fail. Commit `feat(import): check audiobook downloads before replacing files`.

---

### Task 6 (PR 4A): Known mislabelled releases and compat queue removal

**Files:** Modify `src/solarr/acquisition_judging.py`, `src/solarr/compat/{blocklist,queue}.py`; tests in `tests/test_audiobook_acquisition.py`.

**Rules**
- *Known mislabelled releases:* for an `ImportVerifyingModule`, a release is refused while a covered item has a file, when an imported record of that item has its title or link and a quality other than the one its name gives: "already imported, and it was MP3 Low, not FLAC", `RejectionCategory.NOT_UPGRADE`. An entry that was cleared counts as well; one that kept no quality refuses by its title alone, "already imported once". When the item's file is gone the release may be fetched again.
- *Compat queue removal:* single and bulk `DELETE` look the acquisition's target up on their own surface first, as the queue listing does. Not found is a 404 for one, skipped in bulk.

- [x] Tests, implementation, review (67ef319, 8364ea8, 617c16f).

---

### Task 12 (PR 4A): A media kind can be switched off, and audiobooks start off

Decided on 2026-12-29: people who keep only films and series must not meet audiobooks. One host setting per optional kind, off by default. On gives everything, automatic downloads included; there is no second switch.

**Files:** Modify `src/solarr/{media_types,api,api_models,default_sources,discovery,readmodel}.py`, `src/solarr/routes/{library,views,naming}.py` and whatever else lists titles or records across kinds, `packages/plugin-api/src/solarr_plugin_api/common.py`, `src/solarr/builtins/_newznab.py`, `packages/cli/src/solarr_cli/commands.py`, the CLI's README table, `src/solarr/openapi.json` and both generated clients; create migration `0067_media_kind_enabled` and `tests/test_media_kind_switch.py`. Rewrite the opt-out tests in `tests/test_audiobook_host.py`.

**Interfaces**
- Produces: `MediaTypeDescriptor.optional: bool = False` (audiobook: `True`, and its `acquisition_enabled` becomes `True`); `MediaTypeRegistry.enabled(owner) -> bool`; `modules()` and `acquirable_modules()` give enabled kinds only, `all_modules()` every kind; `acquisition_enabled_for(owner)` is false for a kind that is off.
- Produces: `GET /api/v1/media-kinds` lists every kind with `enabled` and `optional`; `PUT /api/v1/media-kinds/{owner}` with `{"enabled": bool}` (`settings.manage`) answers the row; 404 for an unknown kind, 409 with code `media_kind_required` for one that is not optional. CLI: `solarr media-kind list|enable|disable`.
- Produces: `ConfigField.media_kind: str = ""`, the kind a field is for, passed on by the API. `audiobook_categories` names `audiobook`.
- Stored in `host_settings` as `media_kind.enabled.<owner>`, `"true"` or `"false"`; unsaved is off for an optional kind. Read once at start and kept in memory: RSS asks once per claim.

**Rules: what off means**
- *Nothing new:* no search, RSS judging, sweep, upgrade, catalog refresh, missing-file scan, cleanup candidate or manual-import match for the kind. An explicit search, add or refresh of it is refused with code `media_kind_disabled`, "Audiobooks are turned off", in one place.
- *Nothing listed:* library, wanted, cutoff-unmet, calendar, overview counts, history, activity, `resolve`, and the default metadata search leave it out, and `without_source` does not name it.
- *Nothing lost:* no row, file, profile, assignment, format scope, blocklist entry or indexer category changes. Library summaries, path conflicts and identity checks still see every kind. On again shows all as it was.
- *What was started is finished:* a download already sent is still listed in the queue, imported or removed as usual, and an interrupted publication is finished at start.
- *Addressed reads* of one title keep answering, so that a queue entry still opens.
- *Audible:* a new host is no longer offered it at start. The first time a kind is switched on that has no metadata source, its default source is added once; a source someone removes stays removed. A failure there never fails the switch.
- *Upgrade:* 0067 saves `"true"` for audiobooks when the library holds one, and changes nothing else.
- No core code names the audiobook kind (`tests/test_architecture.py`); films and series, and both compat surfaces, answer the same bytes with it on or off.

- [ ] **Step 1: Failing tests** in `tests/test_media_kind_switch.py`
  - `test_audiobooks_are_off_on_a_new_host` and `test_upgrade_turns_audiobooks_on_only_where_the_library_holds_one`.
  - `test_a_kind_that_is_off_is_listed_nowhere`: a book with a file, history and a wanted edition; every listing above without it, then with it after switching on, equal to before.
  - `test_a_kind_that_is_off_is_neither_searched_nor_refreshed`, by sweep, RSS, upgrade, refresh task and explicit call.
  - `test_a_started_download_is_imported_after_its_kind_was_switched_off`.
  - `test_a_required_kind_cannot_be_switched_off`; `test_switching_needs_settings_manage`.
  - `test_switching_on_adds_the_default_source_once`; removed, off and on again → not added again; an existing source → none added.
  - `test_films_and_series_answer_the_same_beside_a_kind_that_is_off`: native and compat bodies, on and off.
  - The opt-out tests use a stub kind with `acquisition_enabled=False`, so that gate stays covered. Existing audiobook host tests switch the kind on through the API or the store, by one shared helper.
- [ ] **Step 2: RED**, then **Step 3: implement** and see **GREEN**. Commit `feat: let audiobooks be switched off, and start them off`.

---

### Task 13 (PR 4A): The switch in the web app

**Files:** Modify `frontend/src/api/{queries,reads,mutations}.ts`, `frontend/src/features/{general-page,naming-page,profiles-page,formats-page,filters,add-page,bulk-edit}.tsx`, the plugin configuration form, `frontend/src/test/media-kinds.ts`, their tests, Lingui catalogs.

**Rules**
- General gets a panel with one switch per optional kind the host lists: "Audiobooks (beta)", "Find, download and organize audiobooks. Turning this off hides them and deletes nothing." No other text. It saves like the neighbouring switches and shows a failure the same way.
- Every other page reads enabled kinds from one shared query; only General reads all. Then audiobooks are missing from the Add page, filters, naming, profile types and starts, format scopes and bulk edit without a check of their own, and a single remaining domain shows no type picker, as before audiobooks existed.
- What is hidden is kept: saving a format scoped to audiobooks, or an indexer with audiobook categories, while the kind is off sends those values back unchanged. A configuration field whose `media_kind` is off is not shown.
- Switching refreshes everything that depends on kinds without a reload.

- [ ] **Step 1: Failing vitest cases** for each rule, with the kind off and on; the no-permission view; a remembered Add page or filter choice of a kind that is now off falls back to the default.
- [ ] **Step 2: Implement** and see them pass. Commit `feat(ui): switch audiobooks on in General settings`.

---

### Task 14 (PR 4A): Prove it end to end and record it

**Files:** Modify `tests/test_audiobook_e2e.py`, `tests/test_audiobook_acquisition.py`, `docs/state-machines.md`, `docs/plugins.md`, `docs/adr/0091-multi-file-item-assets.md`, `docs/changelog/audiobook-*.md`; create `docs/adr/0092-audiobook-acquisition.md`, `docs/adr/0093-optional-media-kinds.md`, `docs/changelog/audiobook-acquisition.md`.

- [ ] **Step 1: Tests**
  - `test_audiobook_is_found_downloaded_and_imported` (e2e, fake Torznab and client): sweep → grab → multi-file MP3 import in an Audiobookshelf folder; then an M4B from RSS replaces all of it; the next sweep grabs nothing.
  - `test_unmonitored_unreleased_and_complete_books_are_not_searched`, by sweep and by RSS.
  - `_film_grabs` gives the sweep a library of its own, so that it has something to grab.
- [ ] **Step 2: Record decisions.** ADR-0092: matching by the library's own titles; strict automatic and lenient manual rules; what counts as a whole book; the 90/110 % and 1 % limits; regrading; opted-out provisioned indexers; that narrators in tags are not checked, since `media_info` keeps no such tag; that notifications cover imports and upgrades but not grabs, which no kind has, unlike the spec's §7. ADR-0093: the rules of Task 12 and why it is a setting and not a build flag. ADR-0091 §"Automatic repair" and `state-machines.md` P5: an incomplete book is still restored by the person; automatic repair is not planned here. File that as an issue. `docs/plugins.md`: `KindScopedIndexer` and `ConfigField.media_kind`.
- [ ] **Step 3: Changelog.** Audiobooks are a beta, off until switched on in Settings, General; what they then do, that monitored books are searched for, and that synced indexers need their Audiobook categories set. The unreleased audiobook entries say nothing that is untrue while the kind is off. Commit `docs: record audiobook acquisition and optional media kinds`.

---

### Task 7 (PR 4A): Search and grab in the web app, and PR qualification

**Files:** Modify `frontend/src/features/{add-page,target-actions,target-header,wanted-page,calendar-page}.tsx` where they gate on `acquisitionEnabled`, `frontend/src/features/{release-candidates,target-page}.tsx`, `frontend/src/test/media-kinds.ts`, their tests, Lingui catalogs, `docker/web-verify/specs/audiobooks.mjs`, `docs/{setup,connecting-apps}.md`.

- [ ] **Step 1: Failing vitest cases:** the Add page offers "search on add" for an audiobook; a book's page offers search and the release list; a release list with no indexer for the kind shows the host's reason and a link to `/settings/indexers`, told apart by the answer's `code` (`no_indexer_for_kind`), not by its text; a book's page shows no availability editor; a refused release can still be grabbed by hand and shows why it was refused.
- [ ] **Step 2: Implement** and see them pass. Keep any gate that reads the flag; remove only text that says audiobooks cannot be searched for.
- [ ] **Step 3: Browser check** `audiobooks`: switch the kind on in General, add, search, see a refused sequel beside an accepted release, grab, at desktop and 390 px. Run `manual-import`, `hand-search` and `search-outcome` for films too.
- [ ] **Step 4: Qualify 0066, 0067 and reads** on a private copy of `.omc/snapshots/latest/solarr.db`: only plugin instance configuration differs (0067 writes nothing without a book); integrity and foreign keys clean; `tools/bench_reads.py` bodies and statement counts equal the baseline; judging a 100-release feed is no slower for a library without audiobooks. Report counts and times only.
- [ ] **Step 5:** `docs/connecting-apps.md` says how to turn on audiobooks for a synced indexer. Full checks, commit `feat(ui): search for audiobooks`, whole-branch review, open PR 4A.

---

### Task 8 (PR 4B): Announce audiobook imports

**Files:** Modify `packages/plugin-api/src/solarr_plugin_api/{notifier,__init__}.py`, `src/solarr/notifications.py`, `src/solarr/compat/{import_events,webhook}.py`, `src/solarr/api.py`; create `src/solarr/import_notifications.py`, `tests/test_import_notifications.py`; extend `tests/test_compat_import_events.py` and `tests/test_notifier_conformance.py`.

**Interfaces — Produces**
- `NotificationSubjectKind.AUDIOBOOK = "audiobook"`; `NotificationSubject` gains `key: str = ""`, `authors: tuple[str, ...] = ()`, `narrators: tuple[str, ...] = ()`. For an audiobook `key` is required, and `id` and `year` may be `0` (it has no numeric id; its year may be unknown). Audiobook payloads carry no `items`. Movie and series rules are unchanged. `NotificationFile` gains `files: tuple[str, ...] = ()`, every placed path in order.
- *Opt-in:* a subject kind other than movie and series goes only to notifiers whose manifest capabilities name it. The bundled webhook does; an older third-party notifier never sees one.
- `ImportNotifications.notification(event: ImportCompleted) -> NotificationEvent | None` in `import_notifications.py`: the compat projection for the kinds it handles, including its `None`, and the native one only for the others, built from the module's presentation, stored metadata and the item file. `dispatch_notification` in `api.py` uses it.
- The webhook's `surface` setting gains `solarr`, whose body is `{"eventType": "import", "kind", "title", "authors", "narrators", "year", "path", "files", "quality", "release", "indexer", "downloadClient", "isUpgrade"}`, for all kinds. `authors`, `narrators` and `files` are lists of strings, empty when unknown; an unknown `year` is `null`. A multi-part book's `file.id` is its item file's, `file.path` the book's folder and `relative_path` that folder below the root.

- [ ] **Step 1: Failing tests:** `test_audiobook_import_builds_a_native_notification` (multi-part: `file.path` is the book's folder, `file.size` the total); `test_solarr_webhook_posts_every_kind`; `test_sonarr_and_radarr_webhooks_never_send_audiobooks` (no request, no failure, no warning); `test_subject_rules_per_kind`; `test_a_notifier_without_the_capability_never_sees_a_book` through real dispatch; `test_a_film_without_a_projection_sends_nothing`; existing Sonarr/Radarr payload tests unedited.
- [ ] **Step 2: RED → implement → GREEN.** The Sonarr/Radarr surfaces return before building a request when the subject is an audiobook. There are no grab notifications for any kind, so none are added.
- [ ] **Step 3:** Update `docs/plugins.md`; commit `feat(notifications): announce audiobook imports`.

---

### Task 9 (PR 4B): Audiobookshelf activity plugin

**Files:** Modify `packages/plugin-api/src/solarr_plugin_api/media_server.py`, `pyproject.toml`; create `src/solarr/builtins/{audiobookshelf,_audiobookshelf}.py`, `tests/test_audiobookshelf.py`.

**Interfaces — Produces**
- `ActivityTarget.kind` accepts `"audiobook"`; its items have an empty locator, as a film's.
- Plugin `org.solarr.audiobookshelf`, capabilities `{"probe", "activity", "audiobook", "audiobookshelf"}`, fields `base_url` and secret `api_key`, sent as `Authorization: Bearer`.

**Requests** (all `GET`; response, page, item, account and time limits as `_jellyfin.py`; no redirects)
- Probe: `/api/me`. Refused when the account is not `admin` or `root`: "the API key must belong to an administrator".
- Inventory: `/api/libraries` → `libraries[]`, keeping `mediaType == "book"`; then `/api/libraries/<id>/items?limit=500&page=<n>` from `page=0` → `results[]`, `total`. Items are minified: `id`, `addedAt`, `isMissing`, `isInvalid`, `media.{id, tags, numAudioFiles, metadata.{title, asin}}`.
- Accounts: `/api/users` → `users[]`, disabled ones included; for each, `/api/users/<id>` → `mediaProgress[]`.
- Sessions: `/api/sessions?sort=createdAt&itemsPerPage=250&page=<n>` from `page=0` → `sessions[]`, `total`; each row repeats its book's description, so larger pages can pass the response limit. This one listing covers every account, disabled and deleted ones included, whose sessions the per-account statistics no longer show. More than 200,000 sessions fail the snapshot. The time limit counts these pages too.

**Rules**
- Only items with audio files are targets. Identifier: `asin`. An item without one is still returned; Cleanup reports the title as unmatched.
- Listened to (`watched=True`) when any account has a progress row for it with `isFinished`, a `finishedAt`, or `currentTime`, `progress` or `ebookProgress` above 0, or any session for it, whosoever, has `timeListening` or `currentTime` above 0. `False` only when every account and every session page was read and says nothing. `None` when `isMissing` or `isInvalid`.
- *Joins:* a progress row by `libraryItemId`, else `mediaItemId` with `media.id`; podcast rows and sessions are ignored. A session by `libraryItemId`, else `bookId` with `media.id`. A session whose ids the inventory lacks (the item was removed and added again) counts for every item with the same ASIN, or the same title, in its `mediaMetadata`. One with neither id nor metadata leaves every otherwise unheard item unknown.
- *Numbers* are finite JSON numbers, `int` or `float`, not negative. Anything else fails the snapshot and never reads as "not listened to". Jellyfin's integer helper does not serve here.
- `keep` is a `keep` tag, as with Jellyfin. `added` is `addedAt` in milliseconds.
- A count that changes between pages, a duplicate id, a malformed value or a failed account read fails the snapshot; nothing is guessed.

- [ ] **Step 1: Failing tests** against a local HTTP stub: `test_snapshot_reads_only_book_libraries_with_audio`; `test_reset_disabled_and_readded_history_still_counts` (a session without a progress row; a disabled account; a deleted one; an item under a new id); `test_session_without_an_item_makes_unheard_books_unknown`; `test_incomplete_session_paging_fails_the_snapshot`; `test_fractional_progress_and_time_count`; `test_malformed_numbers_fail_the_snapshot`; `test_podcast_progress_is_ignored`; `test_first_page_is_read`; `test_missing_items_are_unknown`; `test_an_unreadable_account_fails_the_snapshot`; `test_paging_changes_and_duplicates_fail`; `test_probe_names_a_non_admin_key`; `test_only_get_requests_are_sent`; `test_key_is_redacted_and_never_follows_a_redirect`.
- [ ] **Step 2: RED → implement → GREEN.** Share Jellyfin's helpers by moving them to `builtins/_activity.py` only where both use them unchanged.
- [ ] **Step 3:** Commit `feat(plugins): read listening activity from Audiobookshelf`.

---

### Task 10 (PR 4B): Audiobooks in Cleanup

**Files:** Modify `src/solarr/media/{cleanup,audiobook}.py`, `src/solarr/{cleanup,media_servers,api,api_models}.py`, `packages/cli/src/solarr_cli/commands.py` (both `--preset` arguments), `frontend/src/features/cleanup-page.tsx`, `frontend/src/routing/state.ts`, `frontend/src/api/{reads,queries}.ts`, `frontend/src/i18n/message-manifest.ts`, `src/solarr/preferences.py` (`CleanupPresetChoice`), generated clients, catalogs; `tests/test_cleanup.py`, `cleanup-page.test.tsx`.

**Interfaces**
- `CleanupPreset = Literal["movies", "series", "anime", "audiobooks"]`.
- `AudiobookModule.cleanup_descriptors()` returns `(target, title, "audiobooks", "audiobook", the ASIN identifier, one CleanupItem(key, ()) for the default edition)`. The ASIN is that edition's, so a file of any other edition makes the book unknown.
- `MediaServerService.capabilities(key: str) -> frozenset[str]` reads the manifest. `CleanupService` takes it as `kinds_of: Callable[[str], frozenset[str]] | None = None` and evaluates only descriptors whose `external_kind` is among them. Without it, or when a manifest names none of the known kinds, it evaluates `movie` and `series`, as today.

- [ ] **Step 1: Failing tests:** `test_jellyfin_scan_lists_no_audiobooks` and `test_audiobookshelf_scan_lists_only_audiobooks`; `test_unheard_old_book_is_a_candidate_with_every_part_counted` (40 parts, summed size); `test_listened_kept_unmatched_and_unknown_books_are_not_removable`; `test_removing_a_book_deletes_its_parts_and_leaves_cover_and_siblings`; the film and series cleanup tests unedited; the web filter offers "Audiobooks", sends it, keeps it when the page is reloaded, and reopens with it from the account's remembered view.
- [ ] **Step 2: RED → implement → GREEN.** The stored preset is an unconstrained string (`storage/schema.py:943`), so there is no migration.
- [ ] **Step 3:** Commit `feat(cleanup): review audiobooks with Audiobookshelf`.

---

### Task 11 (PR 4B): Closure

**Files:** `docs/{setup,plugins,architecture}.md`, `docs/adr/0053-*.md` (note), `docs/changelog/audiobook-activity.md`, `docker/web-verify/specs/audiobooks.mjs`.

- [ ] **Step 1:** Operator docs: connecting Audiobookshelf with an administrator's API key, and that a book without an ASIN there is not matched.
- [ ] **Step 2:** End-to-end check in the browser: configure an Audiobookshelf stub, scan, filter to audiobooks, open a candidate; desktop and 390 px. Run `cleanup-review` for films.
- [ ] **Step 3:** Snapshot qualification as in Task 7, plus a Jellyfin-shaped scan on the copy giving the same candidates as `main`.
- [ ] **Step 4:** Full checks, whole-branch review, open PR 4B. Mark the spec's four plans as delivered.

## Not in this plan

Automatic repair of an incomplete book (issue filed in Task 6), adding a second edition in the web app, series bundles and author following (the spec's non-goals), organizing multi-file books, grab notifications, and Jellyfin's audiobook library.
