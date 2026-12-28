# Multi-File Asset Lifecycle (Plan 2 of 4) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver M:N multi-file item asset storage, per-part safe removal & transfer protection, `incomplete` missing-file semantics, `ffprobe` cover-art/tag support, media-owned `ContentClassifier` + structured multi-segment `unit_layout`, and crash-safe journaled multi-file automatic import—verified with synthetic multi-file fixtures before any audiobook catalog exists.

**Architecture:** Supersede ADR-0081 with ADR-0091: keep `item_files` as the logical per-item header (preserving existing row IDs, `ItemFile.path` as the deterministic first primary part, `size` as total, and Sonarr/Radarr `compat_resource_ids` 1:1) and add `item_file_parts(id, item_file_id, position, path, role, size, missing)` with `catalog_generation` counter 3 + `target_revisions` counter 6 triggers and bulk hydration. Keep `FileOrganizationStore.commit_repath` synchronized in Task 1 so Organize never breaks. Introduce `ContentClassifier` (receiving requested items so single-item movie grabs retain largest-file selection), structured `ImportLayout` (`target_folder` + per-part relative paths, persisting folder depth on `acquisitions`), and a minimal multi-part import journal (`staging → publishing → retiring → done`, forward-only once `os.replace` begins, committing inventory + acquisition state + `retiring` in one transaction). Multi-part `file_organization` previews block cleanly with an explicit reason until grouped multi-move organization lands (Task 8 or post-Plan 3), and manual-import API/UI unit selection moves to Plan 3 (keeping service-level multi-part safety here).

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy/SQLite + Alembic, Pydantic, ffprobe, pytest, ty, Ruff; `solarr-sdk-python`, `solarr-cli`, React 19 / TypeScript client.

**Spec:** `docs/superpowers/specs/2026-12-27-audiobook-support-design.md`

**Branching note:** Execute on a fresh branch `feat/multi-file-assets` branched from `main` after PR #85 (`feat/audiobook-foundations`) merges (copy this plan to `docs/superpowers/plans/2026-12-28-multi-file-assets.md` on that branch). Can optionally be landed as two PRs: **2A (Tasks 0–4: storage, consumers, removal, missing states, probing)** and **2B (Tasks 5–8: classifier, structured layout, journaled multi-part import, verification)**.

## Global Constraints

- **ADR-0081 migration invariants (all 6 enforced in ADR-0091):**
  1. Never store device/inode as an asset's durable identity.
  2. Keep issued `compat_resource_ids`, retire replaced ones, never reuse one.
  3. Carry both `catalog_generation` counter 3 (`host_fact_generation_*`) and counter 6 (`target_revision_*`) triggers on `item_files` and `item_file_parts`, created **after** the backfill so existing targets are not stamped during migration.
  4. Keep probed `media_info` keyed solely by path (never duplicate `media_info_json` onto parts); leave video subtitles read from disk (ADR-0069, ADR-0070).
  5. Run the migration `0061` active-work guard **before** the first `CREATE TABLE` (SQLite DDL survives rollback) and block only on genuinely active operations (`state IN ('queued', 'running')`, whatever the entry phases; a failed move rests in `publishing` inside a `partial` operation that startup never revisits), with an actionable recovery message ("start the previous version once to finish or reconcile organization"). Do **not** brick startup on resting `interrupted` or `partial` rows; verify pre-0061 `partial` and `interrupted` ops remain retryable after upgrade. Reject lossy downgrade once multi-part rows exist.
  6. Qualify migration `0061` on a copied populated database (human-fetched snapshot via `tools/prod_snapshot.py fetch` per `docs/development.md:99-125`, plus seeded multi-episode and pre-0061 `partial`/`interrupted` org fixtures).
- **No `if is_tv:` or media-kind branches in core** (`tests/test_architecture.py` stays green).
- **Preserve existing single-file & multi-episode video behavior, Sonarr/Radarr compat (byte-identical inventory hash in `cleanup.py` for 1-part items), and independent TV season-pack imports.**
- **Never swap whole directories on import/upgrade:** unmanaged files (`cover.jpg`, Audiobookshelf `metadata.json`) survive untouched.
- **Do not bump `MEDIA_INFO_REVISION`:** add defaulted `tags` to `MediaFacts` (defer `chapters` / `-show_chapters` to Plan 3 where audiobooks consume them).
- **Strict `ty`, `ruff format --check .`, `ruff check`, `vp check`, CLI/SDK/TS client sync (`export_native_openapi.py` → `generate_python_sdk.py` → `generate:api`), `docs/state-machines.md` update, changelog fragment, and mutation checks on data-integrity paths.**

## Review Focus

1. A multi-episode video shared by two episodes (M:1) migrates into `item_file_parts`, preserves `compat_resource_ids` and `cleanup.py` inventory hash byte-for-byte, counts bytes once in `library_summaries` and `cleanup`, refuses single-episode file deletion, and succeeds on whole-target removal (Tasks 1–2).
2. `FileOrganizationService` (Organize) continues to work identically for movies/episodes after Task 1 because `FileOrganizationStore.commit_repath`, `validate_entry`, and `paths_at` keep header + `item_file_parts` synchronized without changing `_record_snapshot` keys, and pre-0061 `partial`/`interrupted` ops remain retryable (Task 1).
3. A live seeding torrent whose only library connection is chapter 39 (missing telemetry, alias, or hardlink) is never flagged unused by `unused_transfers.py` or deleted with data by `acquisition_removal.py`; failing to delete chapter 17 during library removal retains ownership of all surviving parts (Task 2).
4. Losing chapter 17 of a 40-chapter book marks `incomplete=True` without forgetting the other 39 or auto-unmonitoring; restoring chapter 17 clears `incomplete` on the next scan (bypassing the early-return fast path); an active import journal makes `missing_files._busy` skip the target (Task 3).
5. Genuine Motion-JPEG AVI video (`attached_pic=0`) stays classified as video while an `.m4b`/`.mp3` with embedded cover art (`attached_pic=1`) returns `MediaFacts.video is None`; single-item movie + featurette grabs still pick only the largest video (Tasks 4–5).
6. A crash at any phase of replacing 40 MP3s with 1 `.m4b` (or 40 MP3s reusing `01.mp3`) — in `staging`, mid-`publishing`, after `retiring` commit, with same-inode `os.replace`, or with an unmounted root folder — reconciles safely on startup before `acquisition_monitor.start()` without leaving mixed chapters or deleting unmanaged `metadata.json` / `cover.jpg` (Task 6).

## Files

| File | Responsibility |
| --- | --- |
| `docs/adr/0091-multi-file-item-assets.md` (new), `docs/adr/0081-item-file-asset-ownership.md`, `docs/adr/README.md`, `docs/state-machines.md`, `docs/changelog/multi-file-assets.md` (new) | ADR-0091 superseding ADR-0081, state machine docs, changelog |
| `src/solarr/files.py`, `src/solarr/storage/schema.py`, `src/solarr/storage/files.py`, `src/solarr/storage/file_organization.py`, `src/solarr/compat/importers.py` | `ItemFilePart`, `ItemFile.parts`/`all_paths`/`incomplete`, `item_file_parts` table, bulk hydration, synchronized `commit_repath`/`validate_entry`/`paths_at` |
| `src/solarr/storage/migrations/versions/0061_item_file_parts.py` (new) | Active-work guard → `item_file_parts` DDL → backfill → counter 3 & 6 triggers → lossy-downgrade guard |
| `src/solarr/acquisition_removal.py`, `src/solarr/unused_transfers.py`, `src/solarr/library.py`, `src/solarr/storage/library_summaries.py`, `src/solarr/cleanup.py`, `src/solarr/api.py`, `src/solarr/media_analysis.py`, `src/solarr/readmodel.py`, `src/solarr/native.py`, `src/solarr/api_models.py`, `src/solarr/routes/library.py` | All-part path enumeration, per-part ADR-0088 safe removal, `api.py` media-analysis callbacks, cleanup fingerprint, additive `parts` & `incomplete` on native payloads |
| `src/solarr/missing_files.py`, `src/solarr/upgrades.py` | `present`/`incomplete`/`missing` states, restored-part recheck, busy journal guard |
| `src/solarr/media_info.py` | `attached_pic == 1` cover-art rule, defaulted bounded `tags` on `MediaFacts` (keep revision 2), `from_json`/`from_stored` validation |
| `src/solarr/media/content.py` (new), `src/solarr/media/{movie,tv,_naming,__init__}.py`, `src/solarr/acquisition_contract.py`, `src/solarr/acquisition_content.py`, `src/solarr/naming.py`, `src/solarr/storage/acquisitions.py` | `ContentClassifier`, `ImportUnit`, `UnitPart`, `UnitCompleteness`, `ImportLayout` (`target_folder` + per-part names) with persisted folder depth |
| `src/solarr/storage/migrations/versions/0062_import_unit_journal.py` (new), `src/solarr/storage/import_journal.py` (new), `src/solarr/acquisition_import.py`, `src/solarr/manual_import.py`, `src/solarr/file_organization.py` | Minimal multi-part publication journal (`staging → publishing → retiring → done`), startup reconciliation before monitor start, single-transaction commit, multi-part auto-import & upgrade retirement, manual-import service-level part checks, blocking multi-part items in Organize preview |
| `src/solarr/openapi.json`, `packages/sdk-python/`, `packages/cli/`, `frontend/src/api/{reads.ts,generated/}`, `frontend/src/features/target-items.tsx` | Regenerated clients + additive part-reading safety |

---

### Task 0: Supersede ADR-0081 with ADR-0091 and document contracts

**Files:**
- Create: `docs/adr/0091-multi-file-item-assets.md`
- Modify: `docs/adr/0081-item-file-asset-ownership.md` (add `Superseded by: ADR-0091` pointer)
- Modify: `docs/adr/README.md` (index 0091)
- Modify: `docs/state-machines.md` (document multi-part import journal phases & `incomplete` state)
- Test: `uv run --no-sync pytest -m reads_docs -v`

- [ ] **Step 1:** Write ADR-0091 settling every P0 contract explicitly:
  - Authoritative `item_file_parts` child table (`position`, `path`, `role`, `size`, `missing`; no stored `relative_path`) with header `path` = first primary part and header `size` = total.
  - Complete `incomplete` semantics across Wanted/RSS (counts as present so mount glitches never re-download), API/UI (surfaced flag), import (`_not_an_upgrade` already accepts equal quality), removal (missing parts report `already_missing`), and automatic repair (deferred to Plan 4).
  - Forward-only multi-part publication journal (`staging → publishing → retiring → done`, plus `unresolved` review state; rollback only from `staging`; clarifies crash-recovery consistency vs. external media server observation during execution).
  - Exact reading of ADR-0081 invariant 5 (`queued`/`running` operations block migration `0061`; resting `interrupted`/`partial` never block and stay retryable).
  - Managed companion vs. unmanaged sidecar rules (covers/`metadata.json` untouched on upgrade/removal).
- [ ] **Step 2:** Update ADR-0081 pointer, `docs/adr/README.md`, and `docs/state-machines.md`.
- [ ] **Step 3:** Run `uv run --no-sync pytest -m reads_docs -v` and commit `docs(adr): supersede ADR-0081 with multi-file item assets (ADR-0091)`.

---

### Task 1: M:N `item_file_parts` schema, migration `0061`, triggers, bulk hydration & synchronized `FileOrganizationStore`

**Files:**
- Modify: `src/solarr/files.py`
- Modify: `src/solarr/storage/schema.py`
- Create: `src/solarr/storage/migrations/versions/0061_item_file_parts.py`
- Modify: `src/solarr/storage/files.py`
- Modify: `src/solarr/storage/file_organization.py` (`validate_entry`, `commit_repath`, `paths_at`)
- Modify: `src/solarr/compat/importers.py` (ensure single-file `ItemFile` without explicit parts synthesizes its 1 primary part on `record()`)
- Modify: `tests/test_target_revisions.py` (`WATCHED`), `tests/test_host_fact_cache.py`
- Test: `tests/test_storage.py`, `tests/test_target_revisions.py`, `tests/test_host_fact_cache.py`, `tests/test_file_organization.py`, `tests/test_file_organization_safety.py`, `tests/test_projection.py`, `tests/test_compat_reads.py`

**Interfaces:**
- Produces in `src/solarr/files.py`:
  ```python
  PartRole = Literal["primary", "supplemental"]


  @dataclass(frozen=True, slots=True)
  class ItemFilePart:
      path: str
      role: PartRole = "primary"
      size: int | None = None
      position: int = 0
      missing: bool = False


  @dataclass(frozen=True, slots=True)
  class ItemFile:
      ...  # existing fields unchanged; `path` = first primary part, `size` = total
      parts: tuple[ItemFilePart, ...] = ()

      @property
      def all_paths(self) -> tuple[str, ...]:
          return tuple(part.path for part in self.parts) if self.parts else (self.path,)

      @property
      def primary_parts(self) -> tuple[ItemFilePart, ...]:
          return (
              tuple(p for p in self.parts if p.role == "primary")
              if self.parts
              else (ItemFilePart(self.path, "primary", self.size),)
          )

      @property
      def incomplete(self) -> bool:
          return any(part.missing for part in self.primary_parts)
  ```
- Migration `0061` exact order:
  1. **Guard BEFORE any DDL:** query `file_organization_operations`; refuse with actionable `RuntimeError` if any op is `state IN ('queued', 'running')`. Resting `partial`/`interrupted` ops never block, even with an entry in `publishing` or `recorded` (ADR-0091 section 5).
  2. Create `item_file_parts(id, item_file_id FK -> item_files.id ON DELETE CASCADE, position, path, role, size NULL, missing)` with `UniqueConstraint("item_file_id", "position")`, `UniqueConstraint("item_file_id", "path")`, and `Index("ix_item_file_parts_path", "path")`.
  3. Backfill 1 primary part (`position=0, role='primary', missing=0`) per existing `item_files` row without touching `compat_resource_ids`.
  4. **After backfill:** create `catalog_generation` counter 3 (`host_fact_generation_item_file_parts_*`) and counter 6 (`target_revision_item_file_parts_*` joining `item_files`) triggers for `INSERT`, `UPDATE`, `DELETE`.
  5. `downgrade()` refuses if any `item_file_id` has >1 part, otherwise drops triggers and table cleanly.
- `ItemFileStore`:
  - `record()` synthesizes `(ItemFilePart(item_file.path, "primary", item_file.size, 0, False),)` when `parts` is empty (so `acquisition_judging` and `compat/importers` continue working untouched), and derives header `path` / `size` through one helper shared with `FileOrganizationStore.commit_repath`.
  - Bulk-hydrates `item_file_parts` in `_read_files` and `_value` (bounded query, zero N+1).
  - `targets_at(path)` and `at_path(path)` query `item_file_parts.path`.
- `FileOrganizationStore`:
  - `validate_entry`, `commit_repath`, and `paths_at` synchronize header + `item_file_parts` in one transaction while preserving exact `_record_snapshot` dict keys so pre-0061 `partial`/`interrupted` operations retry cleanly!

- [ ] **Step 1:** Write failing tests:
  - `test_migration_0061_backfills_single_and_shared_multi_episode_files_preserving_compat_ids`
  - `test_migration_0061_refuses_active_org_op_before_ddl_and_allows_retrying_interrupted_and_partial`
  - `test_migration_0061_downgrade_refuses_multi_part_inventory`
  - `test_item_file_store_round_trips_multi_part_item_and_resolves_targets_at_any_part`
  - `test_item_file_parts_changes_advance_host_fact_generation_and_target_revisions`
  - `test_file_organization_commit_repath_updates_header_and_part_path_atomically`
- [ ] **Step 2:** Verify RED.
- [ ] **Step 3:** Implement `ItemFilePart`, `ItemFile`, migration `0061`, `ItemFileStore`, and `FileOrganizationStore` synchronization; update `WATCHED` in `test_target_revisions.py` and `test_host_fact_cache.py`.
- [ ] **Step 4:** Verify GREEN across storage, revision, cache, organization safety, projection, and compat read suites + `ty` + `ruff` + commit.

---

### Task 2: All-part path enumeration, safe per-part removal, media analysis, cleanup hash & additive native API

**Files:**
- Modify: `src/solarr/acquisition_removal.py` (all 3 protection paths: incomplete telemetry, exact/alias detection, library paths for unused-transfer check)
- Modify: `src/solarr/unused_transfers.py` (`_LibraryLinks` receives all part paths across all items)
- Modify: `src/solarr/library.py` (per-part ADR-0088 deletion with 5 ms pauses, refusing single-item removal upfront if *any* part is shared with another item/target, deduplicating paths on whole-target removal, marking deleted parts `missing=True` and keeping header if a later part fails to unlink, returning per-part outcomes while keeping aggregate status/error)
- Modify: `src/solarr/api.py:702-710` (wire media-analysis pruning and event callbacks over `all_paths`)
- Modify: `src/solarr/storage/library_summaries.py` & `src/solarr/cleanup.py` (path-deduplicated byte totals; keep `cleanup.py:666-679` inventory hash **byte-identical** for 1-part items while incorporating secondary part paths for multi-part items)
- Modify: `src/solarr/readmodel.py`, `src/solarr/native.py`, `src/solarr/api_models.py`, `src/solarr/routes/library.py` (additive `parts` list & `incomplete: bool` on item-file responses; additive nested part media readings so item-keyed clients keep a representative reading)
- Modify: `frontend/src/api/reads.ts`, `frontend/src/features/target-items.tsx` (preserve path deduplication & safe reading lookup)
- Regenerate: `src/solarr/openapi.json` (`export_native_openapi.py`), `packages/sdk-python/` (`generate_python_sdk.py`), `frontend/src/api/generated/` (`generate:api`)
- Test: `tests/test_unused_transfers.py`, `tests/test_imported_transfer_removal.py`, `tests/test_library_file_removal.py`, `tests/test_library_removals.py`, `tests/test_library_import_removal_race.py`, `tests/test_cleanup.py`, `tests/test_readmodel.py`, `tests/test_upgrades.py`, `tests/test_cli_sync.py`, `tests/test_cli_operations.py`

- [ ] **Step 1:** Write failing tests:
  - `test_unused_transfers_treats_transfer_as_used_when_only_part_39_is_hardlinked`
  - `test_acquisition_removal_protects_transfer_linked_only_via_secondary_part_across_all_three_paths`
  - `test_single_item_removal_refuses_before_unlinking_when_secondary_part_is_shared`
  - `test_multi_part_removal_retains_surviving_parts_and_marks_unlinked_parts_missing_on_midway_error`
  - `test_media_analysis_pruning_and_callbacks_cover_every_part_path`
  - `test_cleanup_inventory_hash_is_unchanged_for_single_part_and_invalidates_on_secondary_part_change`
- [ ] **Step 2:** Verify RED.
- [ ] **Step 3:** Implement all consumer updates, per-part removal, additive native payloads, and regenerate OpenAPI → Python SDK → TypeScript client.
- [ ] **Step 4:** Run tests + mutation checks on `unused_transfers`, `acquisition_removal`, and `library.py` partial removal + `ty` + `ruff` + `vp check` + commit.

---

### Task 3: `present` / `incomplete` / `missing` states in `MissingFileScan`

**Files:**
- Modify: `src/solarr/missing_files.py`
- Modify: `src/solarr/storage/files.py` (`mark_parts_missing(target, item_key, missing_paths)`)
- Modify: `src/solarr/upgrades.py` (expose `mark_parts_missing` through `ItemFileService` and publish change events)
- Modify: `src/solarr/api.py:841` (include active import-journal targets in `MissingFileScan._busy`)
- Test: `tests/test_missing_files.py`

- [ ] **Step 1:** Write failing tests in `tests/test_missing_files.py`:
  - `test_losing_one_part_marks_incomplete_without_forgetting_or_unmonitoring`
  - `test_restored_part_clears_incomplete_even_when_no_files_are_currently_absent` (catches the `:106-107` fast-path bug!)
  - `test_losing_all_primary_parts_forgets_record_and_applies_unmonitor_policy`
  - `test_active_import_journal_causes_missing_scan_to_skip_target`
- [ ] **Step 2:** Verify RED.
- [ ] **Step 3:** Update `MissingFileScan.scan` fast path (`any(_absent(p) for p in f.all_paths) or any(f.incomplete for f in recorded)`), implement three-way reconciliation in `_forget`, and wire busy-journal exclusion.
- [ ] **Step 4:** Verify GREEN + mutation check + commit.

---

### Task 4: `ffprobe` cover-art fix (`attached_pic`) and bounded audio tags

**Files:**
- Modify: `src/solarr/media_info.py`
- Modify: `src/solarr/media_analysis.py`
- Test: `tests/test_media_info.py`, `tests/test_unreadable_video.py`

**Interfaces:**
- `primary_video(document)` in `src/solarr/media_info.py`:
  - Ignore any video stream with `disposition.attached_pic == 1` (even when it is the lone video stream!).
  - Keep the existing `_COVER_ART` (`mjpeg`/`png`) fallback **only** when multiple non-`attached_pic` video streams exist (so genuine Motion-JPEG AVI footage with `attached_pic=0` still parses as video!).
- `MediaFacts` adds defaulted `tags: tuple[tuple[str, str], ...] = ()` (normalized lowercase keys for bounded container/audio tags: `title`, `artist`, `album`, `album_artist`, `composer`, `genre`, `date`, `disc`, `track`, `asin`, `isbn`, `publisher`, `comment`). Keep `MEDIA_INFO_REVISION = 2`; update `to_json`, `from_json`, and `from_stored` with strict validation and legacy-row fallback (`tags=()`). *(Defer `chapters` / `-show_chapters` to Plan 3.)*
- `FfprobeReader.read(..., timeout=)` and `MediaAnalysisService.read_source(..., timeout=)` accept a per-call limit. Task 6 passes the remaining per-unit budget, so 40 tracks cannot each burn 300 s sequentially.

- [ ] **Step 1:** Write failing tests in `tests/test_media_info.py`:
  - `test_primary_video_ignores_lone_attached_pic_cover_art_stream`
  - `test_primary_video_keeps_genuine_mjpeg_video_with_attached_pic_zero`
  - `test_read_probe_extracts_bounded_audio_tags_and_from_stored_reads_legacy_revision_2`
- [ ] **Step 2:** Verify RED.
- [ ] **Step 3:** Implement cover-art fix, bounded `tags`, validation, and per-call timeout forwarding.
- [ ] **Step 4:** Verify GREEN + `ty` + `ruff` + commit.

---

### Task 5: `ContentClassifier`, `ImportUnit`, structured `ImportLayout` & multi-segment folder depth

**Files:**
- Create: `src/solarr/media/content.py`
- Modify: `src/solarr/media/{movie,tv,_naming,__init__}.py`
- Modify: `src/solarr/acquisition_contract.py`, `src/solarr/acquisition_content.py`
- Modify: `src/solarr/naming.py`, `src/solarr/storage/acquisitions.py`, `src/solarr/storage/schema.py` (add nullable `layout_folder_depth: int | None` on `acquisitions` in migration `0062` or here; `NULL` means `1`)
- Modify: `src/solarr/acquisition_import.py` (`_destination`, `_current_layout`, `_read_sources` preserving `_held_media` before early `settling` return)
- Create test: `tests/test_content_classifier.py`
- Test: `tests/test_media_naming.py`, `tests/test_naming_media_tokens.py`, `tests/test_pack_import.py`, `tests/test_subtitle_files.py`

**Interfaces:**
- Produces in `src/solarr/media/content.py`:
  ```python
  class UnitCompleteness(StrEnum):
      COMPLETE = "complete"
      INCOMPLETE = "incomplete"
      AMBIGUOUS = "ambiguous"
      INVALID = "invalid"


  @dataclass(frozen=True, slots=True)
  class UnitPart:
      source: Path
      role: PartRole
      position: int = 0


  @dataclass(frozen=True, slots=True)
  class ImportUnit:
      parts: tuple[UnitPart, ...]
      completeness: UnitCompleteness = UnitCompleteness.COMPLETE
      reason: str = ""
      representative: Path | None = None


  @dataclass(frozen=True, slots=True)
  class ImportLayout:
      target_folder: PurePosixPath
      relative_files: tuple[PurePosixPath, ...]  # 1:1 with unit parts


  @runtime_checkable
  class ContentClassifier(Protocol):
      def classify_transfer(
          self, files: Sequence[str], *, requested_items: int
      ) -> tuple[ImportUnit, ...]: ...
      def valid_probe(self, facts: MediaFacts | None) -> str | None: ...
      def unit_layout(
          self, items: tuple[MediaItem, ...], unit: ImportUnit, file: FileFacts | None = None
      ) -> ImportLayout: ...
  ```
- `VideoContentClassifier` (on `MovieModule` and `TvModule`):
  - When `requested_items == 1`, retains the largest-file selection rule (so a movie + featurette yields 1 unit, never 2 competing units).
  - When `requested_items > 1`, yields one 1-part unit per non-sample video (preserving independent TV season packs).
  - `valid_probe` accepts `None` (ffprobe disabled/absent) and accepts non-video facts without rejecting unless `UnreadableVideo` was raised, matching current video behavior.
  - Default `unit_layout` wraps `import_layout` with `folder_depth = 1`.
- `_destination` uses explicit `folder_depth` (replacing hardcoded `layout.parts[0]` / `layout.parts[1:-1]`): when `TargetDetails.path` exists, appends only `layout.parts[folder_depth:]` (never doubling `Author/Series/Book`!); when falling back to `library_root`, appends all parts with path-traversal guards.

- [ ] **Step 1:** Write failing tests:
  - `test_video_classifier_selects_largest_video_for_single_item_movie_with_featurette`
  - `test_video_classifier_yields_independent_units_for_multi_item_season_pack`
  - `test_multi_segment_target_folder_never_doubles_recorded_target_path_and_rejects_traversal`
  - `test_synthetic_multi_part_classifier_names_40_parts_uniquely_and_flags_unseen_as_incomplete`
- [ ] **Step 2:** Verify RED.
- [ ] **Step 3:** Implement `src/solarr/media/content.py`, `VideoContentClassifier`, structured `ImportLayout` + `folder_depth`, and `_held_media` preservation on early `settling` return.
- [ ] **Step 4:** Verify GREEN + `ty` + `ruff` + commit.

---

### Task 6: Minimal multi-part import journal (`0062`), crash recovery & automatic multi-part import

**Files:**
- Create: `src/solarr/storage/migrations/versions/0062_import_unit_journal.py` (adds `import_unit_journals`, `import_unit_journal_parts`, and nullable `acquisitions.layout_folder_depth`)
- Create: `src/solarr/storage/import_journal.py`
- Modify: `src/solarr/storage/schema.py`
- Modify: `src/solarr/acquisition_import.py`
- Modify: `src/solarr/api.py` (reconcile journals at startup **before** `acquisition_monitor.start()`)
- Create test: `tests/test_multi_file_import.py`
- Test: `tests/test_pack_import.py`, `tests/test_import_upgrade_guard.py`, `tests/test_import_security_and_locking.py`

**Interfaces:**
- **Journal scope & phases:** Used only when a unit has `len(unit.parts) > 1` or replaces a multi-part asset (leaving single-file video imports completely untouched!).
  - Phases: `staging` → `publishing` → `retiring` → `done` (plus `rolled_back` reachable **only** from `staging`, and `unresolved` when recovery evidence is missing or an unexpected foreign file sits at a destination — never silently deleting files!).
  - Stores: target, item_keys, acquisition_id, root_path, every staged temp path + destination path + expected filesystem identity, and superseded old managed part paths.
  - **Forward-only once `publishing` begins:** because `os.replace` can overwrite an existing chapter name (`01.mp3`), once `publishing` starts recovery proceeds *forward* from recorded staged files (handling same-inode `os.replace` no-op by unlinking the redundant stage file, and skipping recovery while `_unavailable(root)` reports an unmounted root folder!).
  - **One atomic commit:** inventory update (`ItemFileStore.record`), acquisition state transition, and journal phase → `retiring` commit in **one SQLite transaction** (no `commit_pending()` in between). Then superseded old managed parts are unlinked (never wiping unmanaged `cover.jpg` or `metadata.json`), and journal → `done`.
- **Completeness mapping in `acquisition_import.py`:**
  - `INCOMPLETE` or incomplete probe after budget → `_hold` (retry on next poll)
  - `INVALID` → `_fail_and_block`
  - `AMBIGUOUS` → fail **without** blocklisting, with a manual-import message
- **Protection of pending journal sources:** `acquisition_removal.py` and `unused_transfers.py` treat active journal source paths as protected until reconciled.
- **ADR-0091 section 4 is the binding contract** for everything the bullets above leave open: journal rows committed before the first staged byte; the ordered destination-first recovery decision; `retiring` always reaching `done`; `unresolved` being open and re-checked by every reconcile; reconciling before an import attempt with an open entry; Organize (`file_organization.py`), library removal (`library.py`), other imports and the missing-file scan refusing or skipping a title with an open entry; and what removing the acquisition does in each phase.
- **Probe budget:** parts of a multi-part unit are read with `read_source(path, timeout=<time left in SOURCE_READ_BUDGET>)`, and a part left unread when the budget ends makes the unit `INCOMPLETE` (hold), never imported unread. One-part video units keep today's call without a timeout, so a slow read is not cut short. Test both.
- **Sibling collision & superseded checks (`acquisition_import.py:932-936`, `:1594-1595`):** compare against every part path, not only header `path`.

- [ ] **Step 1:** Write failing tests in `tests/test_multi_file_import.py` (using a synthetic multi-part module + injected probe fixtures):
  - `test_single_item_40_part_import_places_and_records_all_40_parts`
  - `test_upgrade_40_mp3_to_single_m4b_retires_all_40_parts_and_keeps_unmanaged_metadata_json` (and inverse: 1 `.m4b` → 40 `.mp3`s)
  - `test_completeness_outcomes_hold_incomplete_fail_ambiguous_without_block_and_block_invalid`
  - `test_crash_in_staging_rolls_back_leaving_existing_asset_intact`
  - `test_crash_mid_publishing_reconciles_forward_including_same_inode_and_unmounted_root_guard`
  - `test_crash_in_retiring_after_db_commit_finishes_unlinking_old_parts_on_startup_without_duplicate_events`
  - `test_retiring_reaches_done_when_a_chapter_name_is_reused`
  - `test_recovery_never_replaces_a_foreign_file_and_finishes_once_it_is_moved_away`
  - `test_crash_while_copying_parts_leaves_no_temporary_files_after_recovery`
  - `test_open_entry_refuses_organize_library_removal_and_other_imports`
  - `test_removing_the_acquisition_of_an_unresolved_entry_drops_it_and_leaves_every_file`
- [ ] **Step 2:** Verify RED.
- [ ] **Step 3:** Implement migration `0062`, `ImportJournalStore`, journaled multi-part publication, startup reconciliation before monitor start, and completeness routing.
- [ ] **Step 4:** Run tests + mutation checks (crash phases, unmanaged sidecar preservation, single-item multi-part guard) + `ty` + `ruff` + commit.

---

### Task 7: Manual-import & Organize multi-part safety boundaries (service-level)

*(Manual-import multi-part API/CLI/UI and full multi-move Organize UI ship once a real audiobook producer exists in Plan 3 / follow-up 2C; this task ensures neither service corrupts or orphans multi-part items.)*

**Files:**
- Modify: `src/solarr/manual_import.py` (`_already_has_file` checks any part path via `all_paths` rather than header `path` alone, preventing orphaning chapters 2–40 if chapter 1 is missing; add service-level `import_unit` helper for multi-part adoption)
- Modify: `src/solarr/file_organization.py` (in `_preview_locked`, block multi-part items cleanly with status `"blocked"` and an explicit reason `"multi-file items cannot be organized individually yet"` so a user can never move half a book)
- Test: `tests/test_manual_import.py`, `tests/test_file_organization.py`, `tests/test_file_organization_safety.py`

- [ ] **Step 1:** Write failing tests:
  - `test_manual_import_refuses_item_with_incomplete_multi_part_asset_when_header_part_is_missing`
  - `test_file_organization_preview_blocks_multi_part_item_with_clear_reason`
- [ ] **Step 2:** Verify RED.
- [ ] **Step 3:** Implement both safety guards.
- [ ] **Step 4:** Verify GREEN + `ty` + `ruff` + commit.

---

### Task 8: Full verification, changelog, copied-DB qualification & final review

- [ ] **Step 1:** Add `docs/changelog/multi-file-assets.md` summarizing user- and API-visible changes.
- [ ] **Step 2:** Run full gates matching `tools/git-hooks/pre-push --full`:
  - `uv run --no-sync ruff format --check .`
  - `uv run --no-sync ruff check`
  - `uv run --no-sync ty check`
  - `uv run --no-sync python tools/export_native_openapi.py --check`
  - `uv run --no-sync python tools/generate_python_sdk.py --check`
  - `(cd frontend && ./node_modules/.bin/vp check && ./node_modules/.bin/vitest run && ./node_modules/.bin/vp build)`
  - Full `uv run --no-sync pytest` (including `test_import_security_and_locking.py`, `test_library_import_removal_race.py`, `test_library_removals.py`, `test_upgrades.py`, `test_cli_operations.py`, `test_file_organization_safety.py`, `test_naming_media_tokens.py`, `test_subtitle_files.py`).
- [ ] **Step 3:** Human-assisted copied-real-data qualification (per `docs/development.md:99-125`): run `SOLARR_SNAPSHOT_HOST=... uv run tools/prod_snapshot.py fetch` (if available), then verify `SOLARR_SNAPSHOT=latest uv run --no-sync pytest -n0 tests/test_snapshot_reads.py` and `uv run --no-sync python tools/bench_reads.py --base main`, plus before/after counts & digests across `item_files`, `item_file_parts`, `compat_resource_ids`, and `media_info`.
- [ ] **Step 4:** Run recurring read-only Claude `/simplify` passes + final whole-branch review on Claude Opus 5.6 (High).
