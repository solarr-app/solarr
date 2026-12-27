# Audiobook Foundations (Plan 1 of 4) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver the zero-regression core prerequisites for audiobooks—ADRs 0089–0090, complete internal `MediaTypeRegistry`, `Release.categories`, opaque `ReleaseReader` seam with domain-partitioned RSS/manual-import resolution, internal domain-scoped quality registries/profiles with compat isolation, and explicit `CustomFormat.media_kinds` scoping including the web UI—while keeping all existing Movie/TV and Sonarr/Radarr behavior intact.

**Architecture:** Introduce an internal `MediaTypeRegistry` (`src/solarr/media_types.py`, top-level to avoid circular imports with `solarr.media`) carrying every per-owner capability (module builder, naming, discovery binding, refresh, removal, availability write, manual import) so `api.py`, `cli.py`, and `LibraryStore` stop listing movie and TV by hand. Decouple parsing and decision grading from `solarr_parser.ParsedRelease` behind a per-owner `ReleaseReader`, carry `Release.categories` through Newznab/Torznab so RSS partitions by **media domain** derived from each domain's modules' `feed_categories` (ignoring co-occurring unknown categories when a known one is present, and asking every type only when no category is known), and scope quality registries, profiles, and custom formats by domain/media kind so non-video configuration never leaks into `/sonarr/api/v3` or `/radarr/api/v3`.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy/SQLite + Alembic, Pydantic, pytest, ty, Ruff; React 19, TypeScript, Vitest; `solarr-plugin-api`, `solarr-parser`, `solarr-sdk-python`, `solarr-cli`.

**Spec:** `docs/superpowers/specs/2026-12-27-audiobook-support-design.md`

## Global Constraints

- **Dependency direction:** app → parser, never parser → app; `solarr-parser` remains pure, zero-dependency, and strictly video-focused.
- **`solarr_cli` and `solarr_sdk` never import the application** or the parser; generated SDK (`uv run python tools/generate_python_sdk.py`) and TypeScript client (`pnpm --filter @solarr/frontend generate:api`) are never edited by hand.
- **No `if is_tv:` or media-kind branches in core** (`tests/test_architecture.py` stays green).
- **Compat API surfaces (`/sonarr/api/v3`, `/radarr/api/v3`) preserve upstream behavior exactly:** no non-video quality profile, definition, or custom format may project to or appear on either surface.
- **`solarr-plugin-api` stays contract version 1:** every new field is optional with a backward-compatible default.
- **ADR-0081 stays active during Plan 1:** multi-file asset ADR-0091 lands in Plan 2 alongside the multi-file schema and publication code.
- **Profile `domain` stays internal in Plan 1:** do not expose a single-value `domain` field in native `/api/v1/quality-profiles` or CLI until Plan 3 introduces `"audiobook"`.
- **Strict `ty`, Ruff, and contract-focused tests** (`docs/development.md`, "Test contracts, not implementation").
- **Subsystems 2–4** (Plan 2: Multi-File Asset Lifecycle; Plan 3: Catalog-Only Audiobooks & Manual Import; Plan 4: Acquisition, Notifications & Audiobookshelf) are separate follow-up plans implementing the same spec.

## Review Focus

1. A movie posted in anime (`5070`), a purely unknown/custom category (`8010`), or with no categories (`()`) still resolves to `MovieModule` and is grabbed—while an audiobook tagged `(3000, 3030)` or `(3030, 100013)` resolves **only** to the audiobook domain and never reaches `MovieModule` or suppresses a *Dune* movie grab (Task 4).
2. A Newznab/Torznab release with multiple `<category>` / `<newznab:attr name="category">` tags (including malformed non-integer labels) preserves all valid integer IDs without failing the feed read (Task 2).
3. An existing database with empty `custom_formats.media_kinds = ""` migrates cleanly to `"movie,tv"`, does **not** show a misleading `"Only Movies and TV"` badge in `frontend/src/features/formats-page.tsx` when it covers all known kinds, and a compat delete on Sonarr/Radarr preserves any non-video kind on a shared format (Task 6).
4. Creating or editing a profile in a non-`"video"` domain allocates zero `compat_resource_ids` rows on `sonarr` or `radarr`, and assigning a non-`"video"` profile to a movie/TV target (direct or bulk edit) is refused with `ValueError` / 422 (Task 5).
5. `DecisionPolicy` regrading a stored `ItemFile` after a custom-format edit uses the target owner's `ReleaseReader` without calling `solarr_parser.parse()` directly in core (Task 3).

## Files

| File | Responsibility |
| --- | --- |
| `docs/adr/0089-audiobook-media-model-and-first-party-types.md` (new) | Recording/edition identity & first-party `MediaTypeRegistry` decision |
| `docs/adr/0090-media-reader-seam-and-quality-domains.md` (new) | Opaque `ReleaseReader`, domain RSS category partitioning, quality domains & format scope |
| `docs/adr/README.md`, `PLAN.md` | ADR index entries, scope note |
| `src/solarr/media_types.py` (new) | Complete `MediaTypeDescriptor` and `MediaTypeRegistry` (top-level to avoid `solarr.media` circular imports) |
| `src/solarr/media/reader.py` (new) | `ReleaseReader`, `ReleaseReading`, `VideoReleaseReader` |
| `src/solarr/media/{claims,coordinator,__init__}.py` | Generic `MediaClaim` / `ClaimCoordinator` over opaque readings & domain category partitioning |
| `src/solarr/storage/database.py` | Adapter registration in `LibraryStore` (ADR-0016) |
| `src/solarr/api.py`, `src/solarr/cli.py`, `tests/test_architecture.py` | Compose all per-owner maps (modules, naming, discovery, refresh, removal, availability, manual import) from `MediaTypeRegistry` |
| `packages/plugin-api/src/solarr_plugin_api/indexer.py` | Additive `Release.categories: tuple[int, ...] = ()` |
| `src/solarr/builtins/_newznab.py`, `src/solarr/plugin_results.py` | Extract & validate integer category IDs on `Release` |
| `src/solarr/decision.py`, `src/solarr/formats.py`, `src/solarr/acquisition_judging.py`, `src/solarr/acquisition_import.py`, `src/solarr/rss_sync.py`, `src/solarr/manual_import.py` | Route parsing through `ReleaseReader`; partition RSS & manual import by domain category & reader |
| `src/solarr/quality.py`, `src/solarr/profiles.py`, `src/solarr/sizes.py`, `src/solarr/storage/schema.py`, `src/solarr/storage/quality.py`, `src/solarr/storage/projection.py`, `src/solarr/compat/vocabulary.py`, `src/solarr/compat/quality_profiles.py` | Internal domain-scoped quality registries & profiles, per-domain defaults, compat filtering, parameterized `size_rank` step |
| `src/solarr/storage/migrations/versions/0060_quality_domains_and_format_scope.py` (new) | Add `quality_profiles.domain`, backfill empty `custom_formats.media_kinds` → `"movie,tv"` |
| `src/solarr/storage/formats.py`, `src/solarr/compat/custom_formats.py`, `src/solarr/compat/format_transfer.py`, `src/solarr/api_models.py`, `src/solarr/routes/quality.py` | Explicit `media_kinds` enforcement & compat isolation |
| `frontend/src/features/formats-page.tsx`, `frontend/src/api/generated/`, `src/solarr/openapi.json`, `packages/sdk-python/` | Formats UI "all known kinds" display/editor behavior & regenerated clients |

---

### Task 0: Architecture decision records and scope update

**Files:**
- Create: `docs/adr/0089-audiobook-media-model-and-first-party-types.md`
- Create: `docs/adr/0090-media-reader-seam-and-quality-domains.md`
- Modify: `docs/adr/README.md` (index 0089–0090)
- Modify: `PLAN.md` (note audiobook architecture entering post-v1 work, linking ADRs 0089–0090)
- Test: `uv run pytest -m reads_docs`

- [ ] **Step 1: Write ADR-0089 (`docs/adr/0089-audiobook-media-model-and-first-party-types.md`)**
  Cover: recording-per-target identity with no automatic work merging, independently wanted edition `MediaItem` slots (reusing ADR-0015/ADR-0024), why media types stay first-party behind an internal `MediaTypeRegistry` while integrations stay plugins (amends ADR-0018 Decision 2; builds on ADR-0015, ADR-0016, ADR-0024). Leave `docs/adr/0081-item-file-asset-ownership.md` untouched (it will be superseded by ADR-0091 in Plan 2).

- [ ] **Step 2: Write ADR-0090 (`docs/adr/0090-media-reader-seam-and-quality-domains.md`)**
  Cover: keeping `solarr-parser` pure and video-only, opaque per-owner `ReleaseReader` seam, `Release.categories` with **domain-level** RSS partitioning (asking all types on unknown/custom categories), domain-scoped quality registries/profiles with compat projection filtering, explicit `CustomFormat.media_kinds` (`""` → `"movie,tv"`), and per-domain `SIZE_STEP`.

- [ ] **Step 3: Index ADRs 0089–0090 in `docs/adr/README.md` and note direction in `PLAN.md`**

- [ ] **Step 4: Run documentation contract tests**
  Run: `uv run pytest -m reads_docs -v`
  Expected: PASS

- [ ] **Step 5: Commit**
  ```bash
  git add docs/adr/ PLAN.md
  git commit -m "docs(adr): record audiobook media model, registry, reader seam, and quality domains"
  ```

---

### Task 1: Complete internal `MediaTypeRegistry` and `LibraryStore` adapter registry (behavior-neutral)

**Files:**
- Create: `src/solarr/media_types.py`
- Modify: `src/solarr/storage/database.py`
- Modify: `src/solarr/api.py:95-105,217,468,555-625,670-685,825-840,975-995,1030-1045`
- Modify: `src/solarr/cli.py:285-310`
- Modify: `tests/test_architecture.py`
- Create test: `tests/test_media_registry.py`

**Interfaces:**
- Produces in `src/solarr/media_types.py`:
  ```python
  @dataclass(frozen=True, slots=True)
  class MediaTypeDescriptor:
      owner: str
      presentation_kind: str
      quality_domain: str
      naming: NamingScheme
      feed_categories: tuple[int, ...]
      metadata_kind: MetadataKind
      build_module: Callable[[str | None], AcquirableModule]
      discovery: KindBinding
      remove_target: Callable[[LibraryTarget], None]
      refresh_target: Callable[..., RefreshOutcome]
      availability_write: Callable[[LibraryTarget, str], None] | None = None


  class MediaTypeRegistry:
      def __init__(self, descriptors: Sequence[MediaTypeDescriptor]) -> None: ...
      @property
      def owners(self) -> tuple[str, ...]: ...
      @property
      def descriptors(self) -> tuple[MediaTypeDescriptor, ...]: ...
      def get(self, owner: str) -> MediaTypeDescriptor: ...  # LookupError when unknown
      def domain_for(self, owner: str) -> str: ...
      def naming_schemes(self) -> Mapping[str, NamingScheme]: ...
      def discovery_bindings(self) -> Mapping[MetadataKind, KindBinding]: ...
      def removers(self) -> Mapping[str, Callable[[LibraryTarget], None]]: ...
      def refreshers(self) -> Mapping[str, Callable[..., RefreshOutcome]]: ...
      def availability_writes(self) -> Mapping[str, Callable[[LibraryTarget, str], None]]: ...
      def module_for(self, owner: str, key: str | None = None) -> AcquirableModule | None: ...
      def modules(self) -> tuple[AcquirableModule, ...]: ...
  ```
- Produces in `src/solarr/storage/database.py`:
  - `LibraryStore.register_adapter(owner: str, adapter: OwnerStorageAdapter) -> None` and `LibraryStore.module(owner: str, naming: Mapping[str, str] | None = None, *, key: str | None = None) -> AcquirableModule` with default registration of `"movie"` and `"tv"` adapters, keeping `movie_module` / `tv_module` as thin wrappers.

- [ ] **Step 1: Write failing tests in `tests/test_media_registry.py`**
  - `test_registry_rejects_duplicate_or_blank_owners`: duplicate `owner="movie"` or blank `owner=" "` raises `ValueError`.
  - `test_registry_exposes_all_host_composition_maps`: constructing a registry with movie + tv descriptors returns `owners == ("movie", "tv")`, `domain_for("movie") == "video"`, `naming_schemes()`, `discovery_bindings()`, `removers()`, `refreshers()`, and `availability_writes()` containing only `"movie"`.
  - `test_registry_module_for_passes_target_key_to_builder`: `module_for("movie", key="k1")` invokes the movie builder with `"k1"`; `module_for("unknown")` returns `None`.
  - `test_library_store_loads_registered_owner_module_without_kind_branch`: `store.module("movie", naming)` returns `MovieModule`, `store.module("tv", naming)` returns `TvModule`, and `store.module("unknown", naming)` raises `LookupError`.
  - `test_importing_discovery_and_media_types_has_no_circular_import`: importing `solarr.discovery`, `solarr.library_writes`, and `solarr.media_types` in a fresh subprocess succeeds cleanly.

- [ ] **Step 2: Run test to verify it fails**
  Run: `uv run pytest -n0 tests/test_media_registry.py -v`
  Expected: FAIL (`ModuleNotFoundError: No module named 'solarr.media_types'`)

- [ ] **Step 3: Implement `MediaTypeDescriptor` and `MediaTypeRegistry` in `src/solarr/media_types.py`, register adapters in `LibraryStore`, and wire every composition map in `src/solarr/api.py` and `src/solarr/cli.py`**
  - Keep `solarr.media` free of imports from `solarr.discovery` or `solarr.library_writes`.
  - Replace all six hardcoded `{"movie": ..., "tv": ...}` / `(movie_module, tv_module)` composition blocks in `src/solarr/api.py` (naming, module builders, discovery `KindBinding`s, `remove_movie`/`remove_tv`, `refresh_movie`/`refresh_series`, `manual_import` modules, and `availability_writes`) with lookups on the single `MediaTypeRegistry` instance.
  - Keep `MEDIA_KINDS` in `src/solarr/api.py` derived from the built-in registry (`("movie", "tv")`) so existing callers stay unchanged.

- [ ] **Step 4: Run tests and architecture boundaries**
  Run: `uv run pytest -n0 tests/test_media_registry.py tests/test_architecture.py tests/test_api.py tests/test_discovery.py tests/test_catalog_refresh.py tests/test_target_removal.py tests/test_movie_availability.py tests/test_manual_import.py -v`
  Expected: PASS

- [ ] **Step 5: Run typecheck & lint**
  Run: `uv run ty check && uv run ruff check src/solarr/media_types.py src/solarr/api.py src/solarr/storage/database.py tests/test_media_registry.py`
  Expected: PASS

- [ ] **Step 6: Commit**
  ```bash
  git add src/solarr/media_types.py src/solarr/storage/database.py src/solarr/api.py src/solarr/cli.py tests/test_media_registry.py tests/test_architecture.py
  git commit -m "refactor(media): centralize host composition in internal MediaTypeRegistry"
  ```

---

### Task 2: Add `Release.categories` to `solarr-plugin-api` and populate from Newznab/Torznab

**Files:**
- Modify: `packages/plugin-api/src/solarr_plugin_api/indexer.py:66-105`
- Modify: `src/solarr/builtins/_newznab.py` (XML item parsing into `Release`)
- Modify: `src/solarr/plugin_results.py` (serialization/validation of `Release.categories` across worker IPC)
- Test: `tests/test_indexer_categories.py`, `tests/test_indexer_conformance.py`, `tests/test_plugin_channel.py`

**Interfaces:**
- Produces in `packages/plugin-api/src/solarr_plugin_api/indexer.py`:
  - `Release.categories: tuple[int, ...] = field(default=(), kw_only=True)` — deduplicated positive integers; `0`, negative ints, or `bool` raise `ValueError` / `TypeError`. (Additive, contract version 1.)

- [ ] **Step 1: Write failing tests**
  - In `tests/test_indexer_conformance.py`:
    - `test_release_categories_defaults_empty_and_accepts_positive_ints`: `Release("t", "https://x", protocol="torrent").categories == ()`; `Release(..., categories=(2000, 2040)).categories == (2000, 2040)`.
    - `test_release_categories_rejects_non_positive_or_bool`: `categories=(0,)`, `categories=(-1,)`, `categories=(True,)` raise `ValueError` or `TypeError`.
  - In `tests/test_indexer_categories.py`:
    - `test_newznab_extracts_categories_from_attrs_and_category_elements`: an RSS `<item>` containing `<newznab:attr name="category" value="2040"/>`, `<torznab:attr name="category" value="2000"/>`, `<category>2040</category>`, and a non-numeric `<category>Movies > HD</category>` produces `release.categories == (2040, 2000)` (deduplicated, preserving order, ignoring non-numeric labels without failing the feed).
  - In `tests/test_plugin_channel.py`:
    - `test_release_categories_round_trip_across_plugin_channel`: `Release(..., categories=(3030,))` survives worker-process result validation intact.

- [ ] **Step 2: Run tests to verify they fail**
  Run: `uv run pytest -n0 tests/test_indexer_categories.py tests/test_indexer_conformance.py -k "categories" -v`
  Expected: FAIL (`unexpected keyword argument 'categories'` or missing attribute)

- [ ] **Step 3: Implement `Release.categories`, Newznab/Torznab extraction, and `plugin_results.py` codec**
  - In `_newznab.py`: collect integer values from `<newznab:attr name="category">`, `<torznab:attr name="category">`, and purely numeric `<category>` text nodes, deduplicated in order. Non-numeric category text (e.g. `"Movies > Bluray"`) is skipped without error.
  - In `plugin_results.py`: preserve `categories` as `tuple[int, ...]`, defaulting to `()` when omitted by older external plugins.

- [ ] **Step 4: Run tests**
  Run: `uv run pytest -n0 tests/test_indexer_categories.py tests/test_indexer_conformance.py tests/test_newznab_tv_search.py tests/test_plugin_channel.py -v`
  Expected: PASS

- [ ] **Step 5: Commit**
  ```bash
  git add packages/plugin-api/src/solarr_plugin_api/indexer.py src/solarr/builtins/_newznab.py src/solarr/plugin_results.py tests/test_indexer_categories.py tests/test_indexer_conformance.py tests/test_plugin_channel.py
  git commit -m "feat(plugin-api): carry optional category IDs on indexer Release"
  ```

---

### Task 3: Opaque `ReleaseReader` seam across claims, decision, and acquisition

**Files:**
- Create: `src/solarr/media/reader.py`
- Modify: `src/solarr/media/claims.py`
- Modify: `src/solarr/media/coordinator.py`
- Modify: `src/solarr/media_types.py` (add `reader: ReleaseReader` to `MediaTypeDescriptor`)
- Modify: `src/solarr/media/__init__.py`
- Modify: `src/solarr/decision.py`
- Modify: `src/solarr/formats.py`
- Modify: `src/solarr/acquisition_judging.py`
- Modify: `src/solarr/acquisition_import.py`
- Modify: `src/solarr/rss_sync.py`
- Create test: `tests/test_release_reader.py`

**Interfaces:**
- Produces in `src/solarr/media/reader.py`:
  ```python
  @dataclass(frozen=True, slots=True)
  class ReleaseReading:
      """Media-agnostic decision & naming facts extracted from one opaque reading."""

      release_title: str
      quality_definition_id: str | None
      revision: Revision
      languages: tuple[Language, ...]
      release_group: str | None
      edition: str | None
      #: Opaque module-private payload (e.g. ParsedRelease for video modules).
      detail: object


  class ReleaseReader(Protocol):
      @property
      def domain(self) -> str: ...
      def parse_title(self, title: str) -> ReleaseReading | None: ...
      def parse_candidates(self, release_value: str) -> tuple[ReleaseReading, ...]: ...
      def parse_path_candidates(self, path: str) -> tuple[ReleaseReading, ...]: ...
      def fallback_candidates(self, release_value: str) -> tuple[ReleaseReading, ...]: ...
      def parse_with_context(
          self, release_value: str, context: object
      ) -> tuple[ReleaseReading, ...]: ...
      def parse_path_with_context(self, path: str, context: object) -> tuple[ReleaseReading, ...]: ...
      def release_group(self, title: str) -> str | None: ...


  class VideoReleaseReader:
      """Shared cached ReleaseReader for movie and tv, backed by solarr-parser."""

      ...
  ```
- Consumes: `QualityRegistry` (to map video `(source, resolution, modifier)` → `quality_definition_id` inside `VideoReleaseReader`).
- `MediaClaim` carries an immutable `reading: ReleaseReading` (retaining a typed property or video-module helper over `reading.detail` for existing `ParsedRelease` consumers). `DecisionPolicy` accepts `reader: ReleaseReader` (defaulting to `VideoReleaseReader(registry)` for existing tests) and makes no direct `solarr_parser.parse` calls.

- [ ] **Step 1: Write failing tests in `tests/test_release_reader.py`**
  - `test_video_release_reader_extracts_quality_id_revision_languages_and_group`: `VideoReleaseReader(QualityRegistry()).parse_title("Dune.2021.1080p.BluRay.PROPER.x264-GRP")` returns `quality_definition_id == "bluray-1080p"`, `revision == Revision(2, 0, False)`, `release_group == "GRP"`, and `isinstance(reading.detail, ParsedRelease)`.
  - `test_claim_coordinator_routes_custom_non_video_reader_without_solarr_parser`: register a synthetic non-video `MediaTypeModule` with a custom `ReleaseReader` parsing `"Frank Herbert - Dune (Unabridged) [M4B 128kbps]"` (where `solarr_parser.parse_candidates` returns `()`); `ClaimCoordinator.resolve(...)` returns the synthetic module's claim.
  - `test_decision_policy_grades_and_rescores_via_injected_reader`: a `DecisionPolicy` with a custom `ReleaseReader` + custom `QualityRegistry` grades a stored `ItemFile` and recomputes `ReleaseTitleSpecification` scores without invoking `solarr_parser.parse` (checked with `calls_of` on `solarr_parser.parse`, with a video `DecisionPolicy` call as positive control).
  - `test_decision_and_coordinator_do_not_call_solarr_parser_parse_directly`: AST check confirming `src/solarr/decision.py` and `src/solarr/media/coordinator.py` contain no direct `solarr_parser.parse*` imports.

- [ ] **Step 2: Run tests to verify they fail**
  Run: `uv run pytest -n0 tests/test_release_reader.py -v`
  Expected: FAIL (`ModuleNotFoundError: No module named 'solarr.media.reader'`)

- [ ] **Step 3: Implement `src/solarr/media/reader.py` and refactor `claims.py`, `coordinator.py`, `decision.py`, `formats.py`, `acquisition_judging.py`, `acquisition_import.py`, `rss_sync.py`**
  - Share one `VideoReleaseReader` across `MovieModule` and `TvModule` so neutral parsing runs once per domain per release.
  - Update `formats.ReleaseContext` to hold `reading: ReleaseReading`; video-only specifications (`SourceSpecification`, `ResolutionSpecification`, `QualityModifierSpecification`, `SubtitleLanguageSpecification`) check `isinstance(context.reading.detail, ParsedRelease)` and return `False` for non-video readings.
  - Keep `native.py`'s `/api/v1/resolve` payload unchanged for video readings.

- [ ] **Step 4: Run claims, decision, acquisition, and RSS test suites**
  Run: `uv run pytest tests/test_release_reader.py tests/test_media_claims.py tests/test_quality.py tests/test_release_order.py tests/test_upgrades.py tests/test_formats.py tests/test_rss_sync.py tests/test_acquisition.py tests/test_pack_import.py tests/test_architecture.py`
  Expected: PASS

- [ ] **Step 5: Commit**
  ```bash
  git add src/solarr/media/ src/solarr/decision.py src/solarr/formats.py src/solarr/acquisition_judging.py src/solarr/acquisition_import.py src/solarr/rss_sync.py tests/test_release_reader.py
  git commit -m "refactor(media): decouple claims and decision policy behind opaque ReleaseReader"
  ```

---

### Task 4: Domain-partitioned RSS and manual-import resolution

**Files:**
- Modify: `src/solarr/media/coordinator.py`
- Modify: `src/solarr/rss_sync.py:314-420`
- Modify: `src/solarr/manual_import.py`
- Test: `tests/test_rss_sync.py`, `tests/test_manual_import.py`

**Interfaces:**
- Produces in `src/solarr/media/coordinator.py`:
  - `ClaimCoordinator.resolve(release_value: str, *, scope: tuple[LibraryTarget, ...] = (), categories: tuple[int, ...] = ()) -> frozenset[MediaClaim]`
  - **Domain category derivation (no duplicate category table):** derive each domain's category set directly from the union of `module.feed_categories` across modules sharing `reader.domain` (so `MovieModule` `(2000,)` + `TvModule` `(5000,)` give domain `"video"` → `(2000, 5000)`, while an audiobook module with `feed_categories=(3030,)` gives domain `"audiobook"` → `(3030,)`).
  - **Domain partitioning rule (critical):**
    1. When `scope` is non-empty, evaluate only `scope`.
    2. Otherwise, match each category in `categories` against every domain's derived `feed_categories` (`cat == spec` for non-thousand sub-categories like `3030`, or `cat // 1000 * 1000 == spec` for thousand-family bases like `2000`, `5000`).
    3. **If one or more categories match known domain(s):** evaluate **only** modules belonging to those matched domain(s), **ignoring** any co-occurring unknown or custom categories (so `(3000, 3030)` and `(3030, 100013)` match `"audiobook"` only, and `(5070,)` matches `"video"` — asking both `MovieModule` and `TvModule`).
    4. **Only when NO category in `categories` matches any known domain** (e.g. `categories=()` or `categories=(8010,)`): ask **every** registered module and rely on each domain's `ReleaseReader` to ignore foreign-domain release names.

- [ ] **Step 1: Write failing regression tests in `tests/test_rss_sync.py` (movies + anime + custom categories + "Dune" matrix)**
  Using a real `MovieModule` holding `Dune (2021)` and `Your Name (2016)`, plus a synthetic `audiobook` module (`domain="audiobook"`, `feed_categories=(3030,)`) holding `Dune`:
  - `test_rss_anime_category_still_matches_movie`: `Your.Name.2016.1080p.BluRay.x264-GRP` with `categories=(5070,)` resolves to the movie target and is grabbed.
  - `test_rss_unknown_or_custom_category_still_matches_movie`: `Dune.2021.1080p.BluRay.x264-GRP` with `categories=(8010,)` and with `categories=()` resolves **only** to the movie target and is grabbed even with an audiobook `Dune` registered (because the audiobook reader ignores video scene releases).
  - `test_rss_movie_grab_not_suppressed_by_same_title_audiobook`: `Dune.2021.1080p.BluRay.x264-GRP` with `categories=(2040,)` resolves only to the movie target and is grabbed.
  - `test_rss_audiobook_with_parent_or_custom_category_never_claims_movie`: `Dune 2021 Audiobook M4B` with `categories=(3030,)`, `categories=(3000, 3030)`, and `categories=(3030, 100013)` resolves **only** to the audiobook target and never claims the movie.
  - `test_rss_same_domain_ambiguity_still_skips`: two movies with colliding titles in `categories=(2000,)` still skip (`len(targets) != 1`).

- [ ] **Step 2: Run tests to verify they fail**
  Run: `uv run pytest -n0 tests/test_rss_sync.py -k "anime_category or custom_category or same_title_audiobook or parent_or_custom_category" -v`
  Expected: FAIL (`unexpected keyword argument 'categories'` or movie suppressed)

- [ ] **Step 3: Implement domain category partitioning in `ClaimCoordinator.resolve`, `RssSync._groups`, and reader-aware candidate matching in `manual_import.py`**
  - Derive domain categories from registered modules' `feed_categories` (grouped by `reader.domain`).
  - Pass `categories=release.categories` from `RssSync._groups` into `coordinator.resolve(...)`.
  - In `manual_import.py`: ensure `_candidates` resolves paths only against modules whose reader produces readings for the path.

- [ ] **Step 4: Run tests**
  Run: `uv run pytest -n0 tests/test_rss_sync.py tests/test_manual_import.py tests/test_media_claims.py -v`
  Expected: PASS

- [ ] **Step 5: Mutation check on RSS category guard**
  In a scratch copy (per `docs/development.md`, "Prove a test catches its bug"), test three mutants: (a) ignore `categories` in `ClaimCoordinator.resolve`, (b) restrict `"movie"` to `2000` only, and (c) fall back to all domains whenever *any* unknown category is present alongside a known one. Confirm (a) and (c) fail `test_rss_audiobook_with_parent_or_custom_category_never_claims_movie`, and (b) fails `test_rss_anime_category_still_matches_movie` and `test_rss_unknown_or_custom_category_still_matches_movie`.

- [ ] **Step 6: Commit**
  ```bash
  git add src/solarr/media/coordinator.py src/solarr/rss_sync.py src/solarr/manual_import.py tests/test_rss_sync.py tests/test_manual_import.py
  git commit -m "fix(rss): partition release resolution by media domain categories and reader"
  ```

---

### Task 5: Internal domain-scoped `QualityRegistry`, `QualityProfile`, and compat projection filtering

**Files:**
- Modify: `src/solarr/quality.py`
- Modify: `src/solarr/profiles.py`
- Modify: `src/solarr/sizes.py` (parameterize `step: int = SIZE_STEP` on `size_rank`)
- Modify: `src/solarr/storage/schema.py:387-415`
- Create: `src/solarr/storage/migrations/versions/0060_quality_domains_and_format_scope.py`
- Modify: `src/solarr/storage/quality.py`
- Modify: `src/solarr/storage/projection.py`
- Modify: `src/solarr/compat/vocabulary.py`
- Modify: `src/solarr/compat/quality_profiles.py`
- Modify: `src/solarr/library.py` (bulk-edit profile assignment domain check)
- Test: `tests/test_quality.py`, `tests/test_compat_quality_surface.py`, `tests/test_size_limits.py`, `tests/test_storage.py`, `tests/test_projection_backfill.py`

**Interfaces:**
- Produces in `src/solarr/quality.py`:
  - `VIDEO_DOMAIN = "video"`
  - `QualityDefinition` gains `domain: str = VIDEO_DOMAIN` (with `source`/`resolutions`/`modifier` optional or split onto `VideoQualityDefinition`, so non-video domains define pure `(id, name, domain)` definitions without importing `Source`/`Resolution`/`Modifier`).
  - `QualityProfile` gains `domain: str = VIDEO_DOMAIN` (kept internal to Python & SQLite in Plan 1 — **not** added to native `/api/v1/quality-profiles` or CLI yet).
  - `QualityCatalog`: holds one `QualityRegistry` and default `QualityProfile` per domain so `"unknown"` and intrinsic rank order are scoped per domain, never global.
- Produces in `src/solarr/profiles.py`:
  - `QualityProfileService.effective(target)` resolves the default profile for `self._domain_for(target.owner)` (defaulting to `VIDEO_DOMAIN` when no resolver is passed).
  - `QualityProfileService.assign(target, profile_key)` refuses a profile whose `domain != domain_for(target.owner)` with `ValueError`.
- Produces in `src/solarr/compat/vocabulary.py` & `src/solarr/storage/projection.py`:
  - `QUALITY_PROFILE_PROJECTIONS_BY_DOMAIN: dict[str, tuple[CompatProjection, ...]] = {"video": QUALITY_PROFILE_PROJECTIONS}`
  - `project_quality_profile(session, profile_key, *, domain: str = "video")` allocates IDs **only** for surfaces mapped to `domain`.
- Produces in `src/solarr/sizes.py`:
  - `size_rank(preferred: float | None, size: int | None, runtime: int | None, *, step: int = SIZE_STEP) -> int`

- [ ] **Step 1: Write failing tests**
  - In `tests/test_quality.py`:
    - `test_assign_refuses_profile_of_wrong_domain`: assigning a `domain="audiobook"` profile to `LibraryTarget("movie", "k1")` raises `ValueError`.
    - `test_effective_uses_per_domain_default_profile`: an unassigned target in a custom domain receives that domain's default profile, not `VIDEO_DOMAIN`'s default.
  - In `tests/test_compat_quality_surface.py`:
    - `test_non_video_quality_profile_does_not_project_to_sonarr_or_radarr`: adding a profile with `domain="audiobook"` stores it cleanly in `QualityProfileStore`, creates zero rows in `compat_resource_ids` for `sonarr` or `radarr`, and does not appear in `/sonarr/api/v3/qualityprofile` or `/radarr/api/v3/qualityprofile`.
  - In `tests/test_size_limits.py`:
    - `test_size_rank_respects_custom_domain_step`: 250 MB and 320 MB releases tie under default `200 MB` step but distinguish cleanly with `step=10 * MEGABYTE`.
  - In `tests/test_storage.py`:
    - `test_migration_0060_backfills_existing_profiles_to_video_domain`: upgrading a DB stamped at `0059` sets `quality_profiles.domain = 'video'` on all existing rows without altering existing `compat_resource_ids`.

- [ ] **Step 2: Run tests to verify they fail**
  Run: `uv run pytest -n0 tests/test_quality.py tests/test_size_limits.py -k "wrong_domain or per_domain_default or custom_domain_step" -v`
  Expected: FAIL (`unexpected keyword argument 'domain'` / `'step'`)

- [ ] **Step 3: Implement migration `0060_quality_domains_and_format_scope.py` and internal domain-scoped quality/profile/compat logic**
  - Add `domain: Mapped[str] = mapped_column(String, nullable=False, server_default=text("'video'"))` to `QualityProfileRow`.
  - In `0060`: also execute `UPDATE custom_formats SET media_kinds = 'movie,tv' WHERE media_kinds = ''` (verified in Task 6).
  - Filter `compat/quality_profiles.py` reads/writes to `domain == "video"`.
  - Validate domain match in `QualityProfileService.assign` and `BulkTargetEditService`.
  - Do **not** change `/api/v1/quality-profiles` response/request schema or CLI flags in Plan 1.

- [ ] **Step 4: Run tests**
  Run: `uv run pytest -n0 tests/test_quality.py tests/test_compat_quality_surface.py tests/test_size_limits.py tests/test_storage.py tests/test_projection_backfill.py tests/test_projection.py -v`
  Expected: PASS

- [ ] **Step 5: Commit**
  ```bash
  git add src/solarr/quality.py src/solarr/profiles.py src/solarr/sizes.py src/solarr/library.py src/solarr/storage/ src/solarr/compat/ tests/test_quality.py tests/test_compat_quality_surface.py tests/test_size_limits.py tests/test_storage.py
  git commit -m "feat(quality): scope quality registries and profiles internally by domain with compat isolation"
  ```

---

### Task 6: Explicit `CustomFormat.media_kinds` scoping, compat isolation, and web UI update

**Files:**
- Modify: `src/solarr/formats.py:470-520`
- Modify: `src/solarr/storage/formats.py`
- Modify: `src/solarr/storage/projection.py` (`project_custom_format` scoped by `media_kinds`)
- Modify: `src/solarr/compat/custom_formats.py`, `src/solarr/compat/format_transfer.py`
- Modify: `src/solarr/profiles.py:65-225` (`CustomFormatService`)
- Modify: `src/solarr/api_models.py:1385-1400`, `src/solarr/routes/quality.py:206,251,395-405`
- Regenerate: `src/solarr/openapi.json`, `packages/sdk-python/`, `frontend/src/api/generated/`
- Modify: `frontend/src/features/formats-page.tsx:220-235,540-575,1105-1190,1350-1465`
- Test: `tests/test_format_kinds.py`, `tests/test_formats.py`, `tests/test_format_transfer.py`, `tests/test_compat_quality_surface.py`, `tests/test_importers.py`, `frontend/src/features/pages.test.tsx` (or dedicated formats-page Vitest file)

**Interfaces:**
- Produces in `src/solarr/formats.py`:
  - `DEFAULT_VIDEO_KINDS: frozenset[str] = frozenset({"movie", "tv"})`
  - `CustomFormat.media_kinds: frozenset[str] = DEFAULT_VIDEO_KINDS` — `__post_init__` rejects an empty `frozenset()` with `ValueError`, and `applies_to(kind)` returns `kind in self.media_kinds` (no wildcard empty set).
  - `project_custom_format(session, format_key, *, media_kinds: frozenset[str])` projects only onto surfaces whose kind in `SURFACE_KINDS` is in `media_kinds`.
- Produces in `frontend/src/features/formats-page.tsx`:
  - A format whose `mediaKinds` includes every kind returned by `mediaKindsQuery()` renders **without** the `"Only ..."` restriction badge (so migrated `["movie", "tv"]` formats display identically to today on a movie+TV host, and naturally show `"Only Movies and TV"` once `"audiobook"` is added in Plan 3).
  - `blankDraft()` initializes `mediaKinds` to the known kinds (all checked / "every kind"), and saving/importing with "Every kind" sends all known kinds instead of `[]`.

- [ ] **Step 1: Write failing backend & frontend tests**
  - In `tests/test_format_kinds.py`:
    - `test_migration_0060_converts_empty_format_media_kinds_to_movie_and_tv`: a DB stamped at `0059` containing a `custom_formats` row with `media_kinds = ''` migrates to `frozenset({"movie", "tv"})`, so `applies_to("audiobook") is False`.
    - `test_custom_format_rejects_empty_media_kinds`: `CustomFormat(None, "k", "Name", (spec,), media_kinds=frozenset())` raises `ValueError`.
    - `test_audiobook_only_custom_format_does_not_project_to_compat_surfaces`: adding a format with `media_kinds=frozenset({"audiobook"})` allocates zero `compat_resource_ids` on `sonarr` or `radarr` and is invisible on both compat endpoints.
    - `test_compat_delete_on_radarr_preserves_audiobook_scope_if_shared`: a format with `media_kinds=frozenset({"movie", "audiobook"})` deleted via `/radarr/api/v3/customformat/{id}` drops `"movie"` and retains `"audiobook"`.
    - `test_video_negated_specification_returns_false_for_non_video_reading`: evaluating a negated `SourceSpecification(Source.BLURAY, negate=True)` against a non-video `ReleaseReading` safely returns `False`.
  - In frontend Vitest tests (`frontend/src/features/`):
    - `test_format_covering_all_known_kinds_omits_only_restriction_badge`: a format with `media_kinds: ["movie", "tv"]` when `mediaKindsQuery` returns `["movie", "tv"]` does **not** render the `formats.mediaKinds.only` badge, whereas `media_kinds: ["movie"]` **does**.

- [ ] **Step 2: Run tests to verify they fail**
  Run: `uv run pytest -n0 tests/test_format_kinds.py -k "audiobook or converts_empty or rejects_empty" -v`
  Expected: FAIL

- [ ] **Step 3: Implement explicit `media_kinds` enforcement, compat projection filtering, web UI update, and regenerate clients**
  - Update `CustomFormat` default to `DEFAULT_VIDEO_KINDS` and reject empty `media_kinds` in `__post_init__`.
  - Update native create/import routes (`routes/quality.py`) so omitted/empty `media_kinds` normalizes to `DEFAULT_VIDEO_KINDS`, and `format_transfer.py` defaults to `DEFAULT_VIDEO_KINDS`.
  - Update `CustomFormatStore.add` / `replace` / `fork` to pass `item.media_kinds` into `project_custom_format`.
  - Update the two legacy empty-scope assertions in `tests/test_compat_quality_surface.py` and `tests/test_importers.py` to expect `["movie", "tv"]` / `frozenset({"movie", "tv"})`.
  - Update `frontend/src/features/formats-page.tsx` (`FormatList`, `blankDraft`, `judgesBeyond`, `FormatTransfer`) so covering all known kinds renders without `"Only ..."`, and creating/importing sends explicit kinds.
  - Export OpenAPI first, then regenerate Python SDK and TypeScript client:
    - `uv run python tools/export_native_openapi.py`
    - `uv run python tools/generate_python_sdk.py`
    - `pnpm --filter @solarr/frontend generate:api`

- [ ] **Step 4: Run backend and frontend tests**
  Run: `uv run pytest -n0 tests/test_format_kinds.py tests/test_formats.py tests/test_format_transfer.py tests/test_compat_quality_surface.py tests/test_importers.py tests/test_cli_sync.py -v`
  Run: `pnpm --filter @solarr/frontend exec vitest run`
  Expected: PASS

- [ ] **Step 5: Commit**
  ```bash
  git add src/solarr/formats.py src/solarr/storage/formats.py src/solarr/storage/projection.py src/solarr/compat/custom_formats.py src/solarr/compat/format_transfer.py src/solarr/profiles.py src/solarr/api_models.py src/solarr/routes/quality.py src/solarr/openapi.json packages/sdk-python/ frontend/src/ tests/
  git commit -m "fix(formats): require explicit media_kinds scope, isolate compat, and update formats UI"
  ```

---

### Task 7: Full verification, architecture gates, and baseline check

**Files:** No production code changes (fix any regressions uncovered).

- [ ] **Step 1: Run full Python test suite, strict type checker, and linter**
  Run: `uv run pytest && uv run ty check && uv run ruff check`
  Expected: All tests pass, zero type errors, zero lint errors.

- [ ] **Step 2: Run frontend tests and build**
  Run: `pnpm --filter @solarr/frontend exec vitest run && pnpm --filter @solarr/frontend exec vp build`
  Expected: PASS

- [ ] **Step 3: Run contract & CLI gates**
  Run: `uv run pytest -n0 tests/test_architecture.py tests/test_cli_sync.py tests/test_cli_operations.py`
  Expected: PASS

- [ ] **Step 4: Verify migration & read parity on copied snapshot (if local snapshot exists)**
  Run (when `.omc/snapshots/latest/solarr.db` is present):
  `SOLARR_SNAPSHOT=latest uv run pytest -n0 tests/test_snapshot_reads.py`
  `uv run python tools/bench_reads.py --base main`
  Expected: Identical response bodies on all native and compat reads, within statement and latency budgets.

---

### Next Plans (after Plan 1 lands)

- **Plan 2 (`multi-file-assets`):** ADR-0091 superseding ADR-0081, `item_file_parts` M:N schema & triggers (qualified on copied real data), `ContentClassifier` / `ImportUnit`, journaled multi-file publication, `ffprobe` cover-art fix + chapters/tags, multi-segment target folder naming, manual import, file organization, `incomplete` missing-file state, and safe removal/transfer checks.
- **Plan 3 (`audiobook-catalog`):** `solarr-plugin-api` metadata additions, built-in Audible catalog provider, book + edition schema/module, ABS-compatible default naming (including `{Narrator}` disambiguation), native API/CLI/SDK (exposing profile `domain`), Add & Library browse UI, and manual import of single `.m4b` and multi-file MP3 directories.
- **Plan 4 (`audiobook-acquisition`):** Audiobook release parser, edition matching policy + import-time duration/tag verification, probe-based regrading, indexer `3030` search + RSS, automatic upgrades, notifications, and Audiobookshelf `MediaServer` plugin.
