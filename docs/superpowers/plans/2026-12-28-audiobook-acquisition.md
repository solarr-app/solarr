# Audiobook Acquisition, Notifications & Audiobookshelf (Plan 4 of 4) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A monitored audiobook is found on the user's indexers, downloaded, checked against the recording that was added, imported and upgraded without a person; its import is announced; and Cleanup can review it with Audiobookshelf's listening history.

**Architecture:** A pure name reader states what a release name says, and `AudiobookModule` decides which book that is by looking its own titles and authors up in the name. Automatic grabs need every word of the name explained; a person may overrule. What a name cannot prove is checked at import from the probe, through one new optional module protocol that keeps core media-blind. Audiobookshelf is a read-only `MediaServer` plugin beside Jellyfin.

**Tech Stack:** Python 3.12, FastAPI, SQLite + Alembic, ffprobe, pytest, ty, Ruff; `solarr-plugin-api`, `solarr-sdk-python`, `solarr-cli`; React 19, TypeScript, Lingui, Vite+.

**Spec:** `docs/superpowers/specs/2026-12-27-audiobook-support-design.md` (§2 edition matching, §5 categories, §6 regrading, §7 plugin API)

**PR split (mandatory):** two sequential PRs from `main`.
- **PR 4A (Tasks 1–6):** acquisition. Audiobooks stay opted out until Task 5, after matching, indexers and import checks exist.
- **PR 4B (Tasks 7–10):** notifications, Audiobookshelf, Cleanup.

## Global Constraints

- **No media-type branch in core** (`tests/test_architecture.py`). Core learns of audiobooks only through module protocols, `MediaTypeDescriptor` and plugin manifests.
- **Films and series do not change.** Every edit to `acquisition_judging.py`, `acquisition_import.py`, `rss_sync.py`, `_newznab.py` and `cleanup.py` keeps their results; their existing tests pass unedited, except tests that pin the audiobook opt-out.
- **A name that contradicts the edition is refused outright** (abridged for unabridged, another narrator, another language). **A name that omits a fact is accepted** and checked at import.
- **Plugin purity:** `solarr-plugin-api` gains no dependency; contract stays version 1 and additive; `src/solarr/builtins/*` never import `solarr`.
- **Compat isolation (ADR-0090):** nothing about audiobooks reaches `/sonarr/api/v3`, `/radarr/api/v3` or a Sonarr/Radarr-shaped webhook.
- **Provisioned indexers stay opted out of `3030`** until a person sets their audiobook categories; a sync never resets that choice.
- **Audiobookshelf is read only** (`GET` only), and anything not known for certain is unknown, never "not listened to".
- `MEDIA_INFO_REVISION` stays `2`. Migrations are idempotent and qualified on a private copy of the snapshot.
- Short UI messages; detail goes to the log at info level. Text in issues, PRs and fixtures holds no instance data.
- `openapi.json`, `solarr-sdk-python`, `solarr-cli`, `frontend/src/api/generated/` and Lingui catalogs are regenerated in the task that changes them.
- **Checks per task:** the named tests, `uv run ty check`, `uv run ruff check`, `uv run ruff format --check .`. **Per PR:** `uv run pytest` in the foreground, `./node_modules/.bin/vp -C frontend run check|test|build`, `tools/ui_verify.py` for the changed features and `manual-import`.

## Review Focus

1. **A sequel, bundle or namesake is taken for the book** ("Dune Messiah", "Dune 1-6", the film "Dune 2021 1080p") → refused or unread, never grabbed. `test_automatic_grab_needs_every_word_explained`, `test_uncategorised_film_names_are_never_read_as_audiobooks` (Tasks 1, 2).
2. **The same bad download is fetched again every pass**, because it turned out worse than its name or could not be imported alone → fetched once. `test_release_that_regraded_lower_is_not_grabbed_again`, `test_ambiguous_automatic_transfer_is_blocklisted_once` (Tasks 4, 5).
3. **An abridged or partial recording replaces a complete one** → refused before anything is placed, present files untouched. `test_wrong_runtime_never_replaces_present_files` (Task 4).
4. **The indexers were synced by Prowlarr**, so none searches for audiobooks → the person is told what to set, rather than "nothing found". `test_no_indexer_for_the_kind_is_said` (Task 3), browser check (Task 6).
5. **A book was finished and its progress then reset, or an account is disabled** → still counted as listened to, never offered for deletion as unheard. `test_reset_progress_and_disabled_accounts_still_count` (Task 8).

## Files

| File | Responsibility |
| --- | --- |
| `src/solarr/media/_audiobook_names.py` (new) | Pure reading of a release name: format, bitrate, language, abridgement, narrator, revision, group, words |
| `src/solarr/media/audiobook.py` | Reader delegates to it; lookup of books in a name; claim rules; wanted exclusions; import verification; cleanup descriptors |
| `src/solarr/media/claims.py`, `content.py`, `__init__.py` | `ImportVerifyingModule`, `UnitVerdict` |
| `src/solarr/quality.py` | Default audiobook profile allows `unknown`, ranked lowest |
| `src/solarr/acquisition_import.py` | Settle and verify a unit from its probe before placing it; ambiguous transfers |
| `src/solarr/acquisition_judging.py`, `indexers.py`, `rss_sync.py`, `api.py` | Re-grab guard, indexers that do not search a kind, feed categories of kinds in the library, opt-in |
| `packages/plugin-api/.../{indexer,notifier,media_server}.py` | Additive contract |
| `src/solarr/builtins/_newznab.py`, `src/solarr/compat/indexers.py`, migration `0065_audiobook_indexer_categories.py` (new) | Audiobook categories per indexer |
| `src/solarr/import_notifications.py` (new), `src/solarr/compat/{import_events,webhook}.py` | Native import notification and webhook payload |
| `src/solarr/builtins/{audiobookshelf,_audiobookshelf}.py` (new), `pyproject.toml` | Audiobookshelf activity |
| `src/solarr/{cleanup,media/cleanup,api_models}.py`, `frontend/src/features/cleanup-page.tsx` | `audiobooks` preset; only kinds the server knows |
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
    subtitle: range | None      # words after the title's ":" and before " by "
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
  - `test_ebook_only_names_have_no_reading`: `None` for `City of Bones by Cassandra Clare [ENG / epub]`, `The Great Gatsby by F. Scott Fitzgerald [azw3]`; a reading for `… [ENG / epub m4b]`.
  - `test_words_keep_what_no_rule_explains`: the unexplained words of `Dune Messiah by Frank Herbert [ENG / M4B]` are `dune messiah frank herbert`; of `Dune 1-6 by Frank Herbert [MP3]` include `1` and `6`.
  - `test_subtitle_is_what_follows_the_colon`: `Atomic Habits: An Easy Way by James Clear [M4B]` marks `an easy way`; without a colon it is `None`.
  - `test_path_readings_are_unchanged` in `tests/test_audiobook_module.py`.
- [ ] **Step 2: RED** — `uv run pytest tests/test_audiobook_names.py -n0`; expect an import error.
- [ ] **Step 3: Implement.** Bitrate thresholds are `grade_audio_facts`'s (96, 192 and 128 kbps); `mp3` without a bitrate is `mp3-standard`, `m4b` without one `m4b-standard`. Extract those thresholds from `grade_audio_facts` into one shared function in `quality.py` rather than repeating them. Explained noise is a named frozenset (`audiobook`, `audio book`, `unabridged`, `abridged`, `retail`, `vip`, `freeleech`, `complete`, `read`, `narrated`, `by`, `a`, `the` and format, codec and size words). A trailing `-GROUP` is the group only when attached to the last word without spaces, so `Dune - Herbert` has none. Numbers are never noise.
- [ ] **Step 4:** Give `DEFAULT_AUDIOBOOK_PROFILE` every definition, `unknown` lowest; test `test_default_audiobook_profile_ranks_unknown_lowest` in `tests/test_quality.py`. Saved profiles are untouched.
- [ ] **Step 5: GREEN**, then commit `feat(media): read audiobook release names`.

---

### Task 2 (PR 4A): Decide which book a release is, and whether to take it unasked

**Files:** Modify `src/solarr/media/audiobook.py`, `tests/test_audiobook_module.py`; create `tests/test_audiobook_matching.py`.

**Interfaces**
- Consumes: Task 1's `ReleaseName`; `ClaimScopedModule`, `WantedScopedModule` (`media/claims.py`).
- Produces: `AudiobookModule` implements both protocols. `claim_mismatch`, `claim_refusal`, `claim_preference`, `claim_pack` and `wanted_exclusions` have the protocols' signatures.

**Rules (the decision this task carries)**
- *Finding a book:* a title binding matches when its words appear in the name as a run. A binding also exists for the title before `:` or `(`, and without a leading "The". Titles are found through an index from a binding's first word, so an RSS name does not visit every book.
- *Discovered* (no scope): the title and every author word of two or more letters for at least one author, or an equal ASIN or ISBN. When several books of one library match, only those whose binding is the longest remain.
- *Scoped:* the title or an identifier is enough for a claim.
- *Mismatch* (nobody can grab it for this book): a stated ASIN of another recording in the same library; `abridged` stated against the edition's; stated narrators sharing none with the edition's; a stated language other than the edition's. A fact the edition does not hold contradicts nothing.
- *Refusal* (a person may overrule): no author named — "the name does not say who wrote it"; words left over — "the name also says: messiah". Left over are unexplained words that are not the title, author, known narrators, series, series position or year. A subtitle's words are accepted only when the edition's runtime is known, since the import then checks it.
- *Preference:* a stated ASIN, then a stated narrator, then a stated `unabridged`; `claim_pack` is `None`.
- *Wanted:* an edition whose release date is after today is `unreleased`; undated is released.

- [ ] **Step 1: Failing tests** in `tests/test_audiobook_matching.py`, for a library of *Dune* (Frank Herbert, unabridged, English, Scott Brick, 1,264 minutes) and *Dune Messiah*:
  - `test_discovered_release_needs_title_and_author_or_identifier`: `Dune by Frank Herbert [M4B]` → Dune; `Dune [M4B]` → none; `Dune: House Atreides by Brian Herbert [M4B]` → none.
  - `test_the_longest_title_wins_between_two_books`: `Dune Messiah by Frank Herbert [M4B]` → Dune Messiah alone.
  - `test_automatic_grab_needs_every_word_explained`: with only *Dune* in the library, `claim_refusal` names the word for `Dune Messiah by Frank Herbert [M4B]`, `Dune 1-6 by Frank Herbert [MP3]` and `Dune Saga Books by Frank Herbert`; it is `None` for `Frank Herbert - Dune Chronicles 01 - Dune (Unabridged) [MP3] [64 Kbps]` (series and position known).
  - `test_explicit_contradictions_are_mismatches`: abridged, `read by Simon Vance`, `[GER / M4B]`; each `None` when the edition lacks that fact.
  - `test_subtitle_is_accepted_only_with_a_known_runtime`.
  - `test_accents_initials_and_leading_article_match`: `Les Miserables by Victor Hugo` for *Les Misérables*; `Hobbit by J R R Tolkien` for *The Hobbit* by J.R.R. Tolkien.
  - `test_future_book_is_not_wanted`.
  - `test_film_and_audiobook_dune_each_get_their_own_release` through `ClaimCoordinator` with `MovieModule`, with categories `(2000,)`, `(3030,)` and `()`.
- [ ] **Step 2: RED** — `uv run pytest tests/test_audiobook_matching.py -n0`.
- [ ] **Step 3: Implement.** Compare words in `normalize_title` form. Path claims (`detail.name is None`) keep today's branch unchanged.
- [ ] **Step 4: GREEN** with `tests/test_audiobook_module.py tests/test_audiobook_host.py tests/test_manual_import*.py`, then commit `feat(media): match releases to audiobooks`.

---

### Task 3 (PR 4A): Search indexers for audiobooks

**Files:**
- Modify: `packages/plugin-api/src/solarr_plugin_api/{indexer,__init__}.py`, `src/solarr/builtins/{_newznab,newznab,torznab}.py`, `src/solarr/{indexers,plugin_channel,rss_sync,acquisition_judging}.py`, `src/solarr/compat/indexers.py`, `src/solarr/media/audiobook.py`
- Create: `src/solarr/storage/migrations/versions/0065_audiobook_indexer_categories.py`
- Create: `tests/test_audiobook_indexers.py` (adapter, sync, migration and judging tests of this task)
- Test: `packages/plugin-api/tests/test_contract.py`, `tests/test_builtin_plugin_channel.py`, `tests/test_rss_sync.py`

**Interfaces — Produces**
```python
SEARCH_KIND_AUDIOBOOK = "audiobook"
IndexerQuery.author: str = ""                       # additive

@runtime_checkable
class KindScopedIndexer(Protocol):                  # optional
    def searches(self, kind: str) -> bool: ...

IndexerService.searches(key: str, kind: str) -> bool   # True when the adapter does not say
```
The Newznab/Torznab adapters gain the field `audiobook_categories` ("Audiobook categories"; blank searches `3030`, `none` never searches). `AudiobookModule.search_queries` returns one query of kind `audiobook` with `title` and `author`, its text being the author and the title before any `:` or `(`.

- [ ] **Step 1: Failing tests**
  - `test_audiobook_kind_is_searched_in_its_own_categories`: blank → `cat=3030`; `3030,3040` → both; `none` → no request, `searches("audiobook") is False`.
  - `test_feed_reads_audiobooks_only_when_asked`: with `tv_categories=5030`, a request naming no `3030` reads `5030,2000`, as today; one naming it adds `3030`; `none` never adds it.
  - `test_rss_asks_only_for_kinds_the_library_holds`: no audiobook → no `3030` in the request. A library with no title of any kind keeps today's request.
  - `test_sync_keeps_audiobook_categories` (compat): a new sync stores `none`; after a person sets `3030`, the next sync keeps `3030`.
  - `test_0065_opts_provisioned_indexers_out`: provisioned rows gain `none`; hand-added rows and rows that state a value are unchanged; running twice changes nothing; downgrade removes the field.
  - `test_no_indexer_for_the_kind_is_said`: only `none` indexers → `assess(...)` is not eligible with the reason `no indexer searches for this kind of title; set its categories in Settings`, and no indexer is called.
- [ ] **Step 2: RED**, each file with `-n0`.
- [ ] **Step 3: Implement.** The compat translator adds `none` only when creating: `audiobook_categories` joins `INEXPRESSIBLE`, and `IndexerProvisioning` creates with defaults for inexpressible fields taken from the request (`IndexerRequest.creation_defaults: Mapping[str, str]`), never sent on update. `searches` crosses the worker channel like `minimum_seeders`; failure or absence reads as `True`. Judging filters eligible indexers with it, so a sweep and an RSS pass treat such a host as one with no indexer.
- [ ] **Step 4: GREEN** with `tests/test_plugin_channel.py tests/test_search_sweep.py tests/test_newznab_tv_search.py tests/test_torznab_minimum_seeders.py`, then commit `feat(indexers): search audiobook categories`.

---

### Task 4 (PR 4A): Check a finished download before it is placed

**Files:** Modify `src/solarr/media/{claims,__init__,audiobook}.py`, `src/solarr/acquisition_import.py`; create `tests/test_audiobook_import.py`.

**Interfaces — Produces** (`media/claims.py`)
```python
@dataclass(frozen=True, slots=True)
class UnitVerdict:
    quality: str | None = None   # what the files are; None keeps the release's
    refusal: str | None = None   # why they are not the requested item's

@runtime_checkable
class ImportVerifyingModule(Protocol):
    def settle_units(self, items: tuple[MediaItem, ...], units: tuple[ImportUnit, ...],
                     facts: Mapping[Path, MediaFacts]) -> tuple[ImportUnit, ...]: ...
    def verify_unit(self, items: tuple[MediaItem, ...], unit: ImportUnit,
                    facts: Mapping[Path, MediaFacts]) -> UnitVerdict: ...
```
A module without it (film, series) imports as today.

**Rules**
- *Runtime* is the sum of the parts' probed durations against the edition's `runtime_minutes`. Under 80 % → "it runs 5 h 10 min, the book 21 h 4 min; it may be abridged or incomplete". Over 130 % → "… it may hold more than this book". Skipped when either is unknown or a part is unread.
- *ASIN:* another recording's tag refuses, unless the runtime is within 2 % (one recording has a different ASIN in each marketplace). A matching ASIN does not excuse a wrong runtime.
- *Quality* comes from `grade_audio_facts` over every part, the lowest part counting. Without a probe the release's quality stays, unless it is `unknown`; then the suffix decides.
- *Ambiguous transfers* (several `.m4b`, several folders) become one unit when `order_unit_parts` can order all parts by tag or number and the runtime is within 80–130 %. Otherwise they stay ambiguous.
- *A refusal* is `_ImportRefused`: an automatic grab fails and is blocklisted, a manual one only fails. An ambiguous transfer follows the same rule, with "import it with manual import". The transfer's files stay in the client.

- [ ] **Step 1: Failing tests** in `tests/test_audiobook_import.py`, with synthetic files and a stub `read_source`:
  - `test_quality_is_what_the_files_are`: grabbed as `flac`, probed MP3 at 64 kbps → item file and record both `mp3-low`.
  - `test_wrong_runtime_never_replaces_present_files`: a 40-part present book and a 5-hour download → record failed, blocklisted, all 40 files and rows unchanged, nothing staged.
  - `test_manual_grab_with_wrong_runtime_fails_without_a_block`.
  - `test_longer_transfer_is_refused_as_holding_more`.
  - `test_other_marketplace_asin_with_equal_runtime_is_accepted`, and refused at 10 % difference.
  - `test_numbered_m4b_parts_are_one_book_when_the_runtime_agrees`: three files imported in order; two books in one transfer are not.
  - `test_ambiguous_automatic_transfer_is_blocklisted_once`: a second pass finds the release blocklisted.
  - `test_unknown_runtime_or_missing_ffprobe_imports_by_name`.
  - `test_regrade_survives_a_crash_before_publication`: stop after the record is updated; the next poll imports with the regraded quality.
  - `test_worse_than_its_name_does_not_replace_a_better_file`: a present `m4b-high`, a "FLAC" that is `mp3-low` → refused as not an upgrade.
- [ ] **Step 2: RED** — `uv run pytest tests/test_audiobook_import.py -n0`.
- [ ] **Step 3: Implement** in `ImportService`: `_read_sources` and `_place_and_persist_import` obtain units through one helper that classifies, then settles. Verification runs in `_import_completed` after an open journal entry was dealt with and before `_place_and_persist_import`; a changed quality is stored on the record through `_update` first, so `_import_refusals`, the journal and `_record_files` all read the one value.
- [ ] **Step 4: GREEN**, with `tests/test_multi_file_import.py tests/test_pack_import.py tests/test_import_upgrade_guard.py tests/test_import_journal.py`. Remove each guard in turn (runtime, ASIN, blocklist, stored quality) and see its test fail. Commit `feat(import): check audiobook downloads against the recording`.

---

### Task 5 (PR 4A): Turn acquisition on

**Files:** Modify `src/solarr/api.py` (`acquisition_enabled=True`), `src/solarr/acquisition_judging.py`, `tests/test_audiobook_host.py`, `tests/test_audiobook_e2e.py`, `docs/state-machines.md`, `docs/adr/0091-multi-file-item-assets.md`; create `docs/adr/0092-audiobook-acquisition.md`, `docs/changelog/audiobook-acquisition.md`.

**Interfaces:** `MediaTypeDescriptor.acquisition_enabled` and its API field stay, for a later kind.

- [ ] **Step 1: Failing tests**
  - `test_release_that_regraded_lower_is_not_grabbed_again` (judging): a covered item's present file has this release's title and a quality other than the name's → refused, "already imported, and it was MP3 Low, not FLAC", `RejectionCategory.NOT_UPGRADE`. A film whose file has the name's quality is judged as before.
  - `test_audiobook_is_found_downloaded_and_imported` (e2e, fake Torznab and client): sweep → grab → multi-file MP3 import in an Audiobookshelf folder; then an M4B from RSS replaces all of it; the next sweep grabs nothing.
  - `test_unmonitored_unreleased_and_complete_books_are_not_searched`.
  - `test_video_grabs_are_unchanged_beside_audiobooks`: *Dune* as film and book with uncategorised, `2000`, `3030` and `5070` releases; the film's grabs equal those of a library without the book.
  - Rewrite the opt-out tests in `tests/test_audiobook_host.py` to register a stub kind with `acquisition_enabled=False`, so that the gate stays covered. Compat isolation tests stay as they are.
- [ ] **Step 2: RED**, then **Step 3: implement** and see **GREEN**.
- [ ] **Step 4: Record decisions.** ADR-0092: matching by the library's own titles, strict automatic and lenient manual rules, the 80/130 % and 2 % limits, regrading, opted-out provisioned indexers. ADR-0091 §"Automatic repair" and `state-machines.md` P5: an incomplete book is still restored by the person; automatic repair is not planned here. File that as an issue.
- [ ] **Step 5: Changelog** says that monitored audiobooks are now searched for, how to stop it (unmonitor), and that synced indexers need their Audiobook categories set. Commit `feat: acquire audiobooks automatically`.

---

### Task 6 (PR 4A): Search and grab in the web app, and PR qualification

**Files:** Modify `frontend/src/features/{add-page,target-actions,target-page,wanted-page}.tsx` where they gate on `acquisitionEnabled`, `frontend/src/test/media-kinds.ts`, their tests, Lingui catalogs, `docker/web-verify/specs/audiobooks.mjs`, `docs/{setup,connecting-apps}.md`.

- [ ] **Step 1: Failing vitest cases:** the Add page offers "search on add" for an audiobook; a book's page offers search and the release list; a release list with no indexer for the kind shows the reason and a link to the indexer settings; a refused release can still be grabbed by hand and shows why it was refused.
- [ ] **Step 2: Implement** and see them pass. Keep any gate that reads the flag; remove only text that says audiobooks cannot be searched for.
- [ ] **Step 3: Browser check** `audiobooks`: add, search, see a refused sequel beside an accepted release, grab, at desktop and 390 px. Run `manual-import`, `hand-search` and `search-outcome` for films too.
- [ ] **Step 4: Qualify 0065 and reads** on a private copy of `.omc/snapshots/latest/solarr.db`: only plugin instance configuration differs; integrity and foreign keys clean; `tools/bench_reads.py` bodies and statement counts equal the baseline; judging a 100-release feed is no slower for a library without audiobooks. Report counts and times only.
- [ ] **Step 5:** `docs/connecting-apps.md` says how to turn on audiobooks for a synced indexer. Full checks, commit `feat(ui): search for audiobooks`, whole-branch review, open PR 4A.

---

### Task 7 (PR 4B): Announce audiobook imports

**Files:** Modify `packages/plugin-api/src/solarr_plugin_api/{notifier,__init__}.py`, `src/solarr/compat/{import_events,webhook}.py`, `src/solarr/api.py`; create `src/solarr/import_notifications.py`, `tests/test_import_notifications.py`; extend `tests/test_compat_import_events.py` and `tests/test_notifier_conformance.py`.

**Interfaces — Produces**
- `NotificationSubjectKind.AUDIOBOOK = "audiobook"`; `NotificationSubject` gains `key: str = ""`, `authors: tuple[str, ...] = ()`, `narrators: tuple[str, ...] = ()`. For an audiobook `key` is required, and `id` and `year` may be `0` (it has no numeric id; its year may be unknown). Audiobook payloads carry no `items`. Movie and series rules are unchanged.
- `ImportNotifications.notification(event: ImportCompleted) -> NotificationEvent | None` in `import_notifications.py`: the compat projection for the kinds it knows, else the native one, built from the module's presentation, stored metadata and the item file. `dispatch_notification` in `api.py` uses it.
- The webhook's `surface` setting gains `solarr`, whose body is `{"eventType": "import", "kind", "title", "authors", "narrators", "year", "path", "files", "quality", "release", "indexer", "downloadClient", "isUpgrade"}`, for all kinds. Unknown values are `null`.

- [ ] **Step 1: Failing tests:** `test_audiobook_import_builds_a_native_notification` (multi-part: `file.path` is the book's folder, `file.size` the total); `test_solarr_webhook_posts_every_kind`; `test_sonarr_and_radarr_webhooks_never_send_audiobooks` (no request, no failure, no warning); `test_subject_rules_per_kind`; existing Sonarr/Radarr payload tests unedited.
- [ ] **Step 2: RED → implement → GREEN.** The Sonarr/Radarr surfaces return before building a request when the subject is an audiobook. There are no grab notifications for any kind, so none are added.
- [ ] **Step 3:** Update `docs/plugins.md`; commit `feat(notifications): announce audiobook imports`.

---

### Task 8 (PR 4B): Audiobookshelf activity plugin

**Files:** Modify `packages/plugin-api/src/solarr_plugin_api/media_server.py`, `pyproject.toml`; create `src/solarr/builtins/{audiobookshelf,_audiobookshelf}.py`, `tests/test_audiobookshelf.py`.

**Interfaces — Produces**
- `ActivityTarget.kind` accepts `"audiobook"`; its items have an empty locator, as a film's.
- Plugin `org.solarr.audiobookshelf`, capabilities `{"probe", "activity", "audiobook", "audiobookshelf"}`, fields `base_url` and secret `api_key`, sent as `Authorization: Bearer`.

**Requests** (all `GET`; response, page, item, account and time limits as `_jellyfin.py`; no redirects)
- Probe: `/api/me`. Refused when the account is not `admin` or `root`: "the API key must belong to an administrator".
- Inventory: `/api/libraries`, keeping `mediaType == "book"`; then `/api/libraries/<id>/items?limit=500&page=<n>` until `total`.
- Accounts: `/api/users`, disabled ones included; for each, `/api/users/<id>` and `/api/users/<id>/listening-stats`.

**Rules**
- Only items with audio files are targets. Identifiers: `asin`, `isbn`. An item with neither is still returned; Cleanup reports the title as unmatched.
- Listened to (`watched=True`) when any account has a progress row for it that is finished or past zero, or any listening time. `False` only when every account was read and says nothing. `None` when `isMissing` or `isInvalid`.
- `keep` is a `keep` tag, as with Jellyfin. `added` is `addedAt` in milliseconds.
- A count that changes between pages, a duplicate id, a malformed value or a failed account read fails the snapshot; nothing is guessed.

- [ ] **Step 1: Failing tests** against a local HTTP stub: `test_snapshot_reads_only_book_libraries_with_audio`; `test_reset_progress_and_disabled_accounts_still_count` (no progress row but listening time; progress of a disabled account); `test_podcast_and_ebook_progress_is_ignored`; `test_missing_items_are_unknown`; `test_an_unreadable_account_fails_the_snapshot`; `test_paging_changes_and_duplicates_fail`; `test_probe_names_a_non_admin_key`; `test_only_get_requests_are_sent`; `test_key_is_redacted_and_never_follows_a_redirect`.
- [ ] **Step 2: RED → implement → GREEN.** Share Jellyfin's helpers by moving them to `builtins/_activity.py` only where both use them unchanged.
- [ ] **Step 3:** Commit `feat(plugins): read listening activity from Audiobookshelf`.

---

### Task 9 (PR 4B): Audiobooks in Cleanup

**Files:** Modify `src/solarr/media/{cleanup,audiobook}.py`, `src/solarr/{cleanup,api,api_models}.py`, `packages/cli/src/solarr_cli/commands.py` (both `--preset` arguments), `frontend/src/features/cleanup-page.tsx`, generated clients, catalogs; `tests/test_cleanup.py`, `cleanup-page.test.tsx`.

**Interfaces**
- `CleanupPreset = Literal["movies", "series", "anime", "audiobooks"]`.
- `AudiobookModule.cleanup_descriptors()` returns `(target, title, "audiobooks", "audiobook", asin/isbn identifiers, one CleanupItem(key, ()) per edition)`.
- `CleanupService` receives `kinds_of: Callable[[str], frozenset[str]]`, the connected server's manifest capabilities, and evaluates only descriptors whose `external_kind` is among them. A manifest that names none of the known kinds is evaluated for `movie` and `series`, as today.

- [ ] **Step 1: Failing tests:** `test_jellyfin_scan_lists_no_audiobooks` and `test_audiobookshelf_scan_lists_only_audiobooks`; `test_unheard_old_book_is_a_candidate_with_every_part_counted` (40 parts, summed size); `test_listened_kept_unmatched_and_unknown_books_are_not_removable`; `test_removing_a_book_deletes_its_parts_and_leaves_cover_and_siblings`; the film and series cleanup tests unedited; the web filter offers "Audiobooks".
- [ ] **Step 2: RED → implement → GREEN.** The stored preset is an unconstrained string (`storage/schema.py:943`), so there is no migration.
- [ ] **Step 3:** Commit `feat(cleanup): review audiobooks with Audiobookshelf`.

---

### Task 10 (PR 4B): Closure

**Files:** `docs/{setup,plugins,architecture}.md`, `docs/adr/0053-*.md` (note), `docs/changelog/audiobook-activity.md`, `docker/web-verify/specs/audiobooks.mjs`.

- [ ] **Step 1:** Operator docs: connecting Audiobookshelf with an administrator's API key, and that a book without an ASIN or ISBN there is not matched.
- [ ] **Step 2:** End-to-end check in the browser: configure an Audiobookshelf stub, scan, filter to audiobooks, open a candidate; desktop and 390 px. Run `cleanup-review` for films.
- [ ] **Step 3:** Snapshot qualification as in Task 6, plus a Jellyfin-shaped scan on the copy giving the same candidates as `main`.
- [ ] **Step 4:** Full checks, whole-branch review, open PR 4B. Mark the spec's four plans as delivered.

## Not in this plan

Automatic repair of an incomplete book (issue filed in Task 5), adding a second edition in the web app, series bundles and author following (the spec's non-goals), organizing multi-file books, grab notifications, and Jellyfin's audiobook library.
