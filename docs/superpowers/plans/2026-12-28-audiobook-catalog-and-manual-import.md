# Audiobook Catalog & Manual Import (Plan 3 of 4) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver catalog-only audiobook discovery (Audible public API), recording/edition persistence, Audiobookshelf-compatible naming, domain-exposed quality profiles in API/CLI/UI, `incomplete` multi-part file UI, and crash-safe single-`.m4b` + multi-file MP3 manual import — while keeping automatic search and RSS opted out until Plan 4.

**Architecture:** Extend `solarr-plugin-api` additively (contract v1) with `MetadataKind.AUDIOBOOK`, `MetadataCredit`, `MetadataCollection.position`, and audiobook recording fields on `MetadataResult`/`MetadataCandidate`, preserving strict backward compatibility for existing `target_metadata.result_json` rows. Ship a keyless built-in Audible provider (`org.solarr.audible`) with multi-provider lookup fallback, and a first-party `AudiobookModule` implementing `HostMediaModule` + `ContentClassifier` (carrying manual-import grouping/ordering/grading defaults on `VideoContentClassifier`) backed by `audiobook_targets`/`audiobook_authors`/`audiobook_editions`/`audiobook_edition_narrators` (migration `0063`, counter 1 & 6 triggers). Gate acquisition via `MediaTypeDescriptor.acquisition_enabled = False` (filtering RSS feed categories and claims before `len(targets) != 1` while leaving `ClaimCoordinator` unchanged, gating `ReleaseJudge.resolve`, `SearchSweep`, and `UpgradeService.run()`). Reuse `import_unit_journals` via a single `inventory_json` column (migration `0064` in PR 3B) and per-part non-overwriting `os.link` publication for crash-safe multi-part manual imports, expose `domain` on quality profiles/definitions and `quality_domain`/`presentation_kind`/`acquisition_enabled` solely on `/api/v1/media-kinds`, and update single-file Organize for multi-segment `folder_depth`.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy/SQLite + Alembic, Pydantic, ffprobe, pytest, ty, Ruff; `solarr-plugin-api`, `solarr-sdk-python`, `solarr-cli`; React 19, TypeScript, TanStack Router/Query, React Aria, Lingui, Vite+ (`./node_modules/.bin/vp`).

**Spec:** `docs/superpowers/specs/2026-12-27-audiobook-support-design.md`

**PR split (mandatory):** Land in two sequential PRs from `main`:
- **PR 3A (Tasks 1–7):** Plan 2 carry-over safety fixes (Organize `folder_depth`, publication/pack poll-loop guards, `.m4b` chapter/ASIN probing), `solarr-plugin-api` metadata contract, Audible provider + multi-region lookup fallback, audiobook quality domain, `AudiobookNaming` + `AudiobookModule`, schema/migration `0063`, `acquisition_enabled` opt-out + host wiring, profile `domain` / `/media-kinds` / candidate API + CLI + regenerated clients, `formats-page.tsx` video-domain badge fix, `0063` snapshot qualification, and 3A changelog fragment.
- **PR 3B (Tasks 8–11):** Migration `0064` (`import_unit_journals.inventory_json`), crash-safe multi-part & audiobook manual import (backend, routes, CLI), frontend catalog/settings/profile-domains/`incomplete` UI, frontend multi-part manual import UI, and end-to-end / browser qualification + 3B changelog fragment.

## Global Constraints

- **No `if is_tv:` or owner-string branches in core** (`tests/test_architecture.py` stays green; add `"media/audiobook.py"` to `MEDIA_TYPE_SOURCES`). `manual_import.py` stays media-blind through `ContentClassifier`.
- **Dependency direction & plugin purity:** `solarr-plugin-api` and `solarr-parser` gain zero application/framework dependencies; `src/solarr/builtins/audible.py` and `_audible.py` never import `solarr`; generic host modules never import `solarr.builtins.*`.
- **Recording-per-target identity (ADR-0089):** Solarr never merges distinct audiobook recordings automatically; refreshing refuses region/ASIN changes and preserves explicit user-added edition slots (UI/API for adding secondary edition slots is deferred to Plan 4).
- **Compat isolation (ADR-0090):** Audiobook targets, `"audiobook"` profiles, and audiobook-only custom formats never allocate `compat_resource_ids` or leak onto `/sonarr/api/v3` or `/radarr/api/v3`. Legacy `{"movie", "tv"}` video formats must not apply to audiobooks or show spurious restriction badges in `FormatsPage`.
- **No automatic acquisition in Plan 3:** `MediaTypeDescriptor.acquisition_enabled = False` for `"audiobook"` keeps `SearchSweep`, `UpgradeService.run()`, `RssSync`, and direct search/grab/candidate/operation paths closed for audiobooks until Plan 4.
- **Do not bump `MEDIA_INFO_REVISION`:** keep revision `2`; add defaulted `chapters: int = 0` on `MediaFacts`.
- **Never swap whole directories & ADR-0047 scan contract:** unmanaged files (`cover.jpg`, `metadata.json`) survive untouched; manual import never overwrites existing destination files; `ManualImportService.scan` reads directory entries only (bounded probing runs only in `preview`/`run`, degrading cleanly if `ffprobe` is unavailable).
- **Migrations:** idempotent child-first drop-before-create DDL (ADR-0091 §5), counter 1 & counter 6 (`OLD` + `NEW`) triggers on new catalog tables, lossy-downgrade refusal, qualified on a private copy of `.omc/snapshots/latest/solarr.db`.
- **HTTP status codes (`routes/kernel.py:405-409`):** `ValueError` → **422**, `LookupError` → **404**.
- **UI & sync (`DESIGN.md`):** semantic status always carries text; "one fact, one place" (`quality_domain`, `presentation_kind`, `acquisition_enabled` live only on `/api/v1/media-kinds`); single-item layout governed by `soleItem`; keep `openapi.json`, `solarr-sdk-python`, `solarr-cli`, and `frontend/src/api/generated/` in sync on every PR.
- **Checks:** `uv run pytest` (foreground), `uv run ty check`, `uv run ruff check`, `uv run ruff format --check .`, `./node_modules/.bin/vp -C frontend run check|test|build`, `tools/ui_verify.py`, mutation checks on data-integrity guards.

## Review Focus

Every implied failure mode below is pinned to its owning task's test:

1. **Legacy metadata rows & worker IPC** → `test_target_metadata_round_trips_audiobook_fields_and_reads_legacy_rows`, `test_plugin_results_round_trips_audiobook_candidate_and_result` (Task 1).
2. **Real `.m4b` iTunes atom/chapters, Organize multi-segment depth, and poll-loop copy guards** → `test_ffprobe_reads_real_m4b_with_itunes_freeform_asin_atom_and_chapters`, `test_organize_single_file_with_multi_segment_target_folder_previews_unchanged`, `test_begin_refuses_symlink_and_directory_sources_before_staging`, `test_already_in_place_regular_file_publishes_to_done_without_copying_when_link_fails`, `test_pack_pre_stage_does_not_recopy_held_or_already_placed_files_across_three_polls` (Task 3).
3. **Multi-region discovery, coexisting recordings, non-empty `{Narrator}`, and nested-folder removal** → `test_resolve_with_provider_falls_through_to_matching_region_instance` (Task 2), `test_braced_token_wrapper_renders_braces_only_when_non_empty` (Task 4), `test_library_writes_add_refresh_and_folder_disambiguation`, `test_removing_nested_audiobook_folder_leaves_sibling_and_parent_targets_untouched` (Task 5).
4. **Opt-out completeness, unsolicited `3030` isolation, uncategorized *Dune* movie survival, and compat isolation** → `test_search_sweep_upgrade_run_and_rss_sync_skip_audiobooks_and_isolate_category_3030`, `test_direct_search_candidates_grab_and_operations_refuse_opted_out_media_type`, `test_audiobook_targets_and_profiles_never_leak_to_sonarr_or_radarr_compat` (Task 6).
5. **Cross-domain profile safety & legacy video format badge preservation** → `test_library_writes_add_refresh_and_folder_disambiguation` (Task 5), `test_quality_profiles_and_definitions_expose_and_preserve_domain`, `test_formats_page_does_not_badge_video_domain_formats` (Task 7), `bulk-edit.test.tsx` (Task 9).
6. **Crash-safe multi-part manual import, truncated scans, non-overwrite races, and `incomplete` UI** → `test_scan_groups_40_mp3_chapters_without_reading_file_contents_and_blocks_truncated_scan`, `test_multi_part_manual_import_survives_crash_at_staging_chapter_17_and_pre_commit_without_overwriting` (Task 8), `target-items` incomplete test (Task 9), `import-page.test.tsx` (Task 10), `tests/test_audiobook_e2e.py` (Task 11).

## Files

| File | Responsibility |
| --- | --- |
| `packages/plugin-api/src/solarr_plugin_api/{metadata_provider,__init__}.py`, `src/solarr/storage/metadata.py` | `MetadataKind.AUDIOBOOK`, `MetadataCredit`, `MetadataCollection.position`, audiobook fields on `MetadataResult`/`MetadataCandidate`, backward-compatible JSON storage |
| `src/solarr/builtins/{audible,_audible}.py`, `pyproject.toml`, `src/solarr/default_sources.py`, `src/solarr/metadata.py` | Keyless Audible catalog provider (`org.solarr.audible`), entry point, default source, multi-provider lookup fallback on `None` |
| `src/solarr/quality.py`, `src/solarr/media_info.py`, `src/solarr/import_publication.py`, `src/solarr/acquisition_import.py`, `src/solarr/file_organization.py`, `src/solarr/api.py`, `src/solarr/compat/importers.py` | `AUDIOBOOK_DOMAIN`, `AUDIOBOOK_DEFINITIONS`, `DEFAULT_AUDIOBOOK_PROFILE`, `grade_audio_facts`, `MediaFacts.chapters` + `audible_asin`/`cdek` tag aliases, publication/pack poll-loop guards, Organize `folder_depth`, compat profile domain filter |
| `src/solarr/media/_naming.py`, `src/solarr/media/content.py`, `src/solarr/media/audiobook.py` (new), `src/solarr/media/__init__.py`, `src/solarr/naming.py`, `src/solarr/media/{movie,tv}.py`, `tests/test_architecture.py` | `_STRANDED`/`_tidy` empty-brace stripping for `{{{Token}}}`, `NamingScheme.metadata_folder`, `TitleReading` + manual-import methods on `ContentClassifier`/`VideoContentClassifier`, `AudiobookNaming`, `AudiobookRecord`/`AudiobookEdition`, `AudiobookReleaseReader`, `AudiobookModule` |
| `src/solarr/storage/schema.py`, `src/solarr/storage/migrations/versions/0063_audiobook_catalog.py` (new), `src/solarr/storage/{database,details}.py`, `src/solarr/library_writes.py`, `src/solarr/discovery.py`, `src/solarr/events.py` | Audiobook catalog tables in `0063` (counter 1 & 6 triggers), `LibraryStore` adapter, `add_audiobook`/`refresh_audiobook`/`held`, `KindBinding` collision fallback, universal `expected_domain` check |
| `src/solarr/media_types.py`, `src/solarr/api.py`, `src/solarr/routes/kernel.py`, `src/solarr/rss_sync.py`, `src/solarr/search_sweep.py`, `src/solarr/upgrades.py`, `src/solarr/acquisition_judging.py`, `src/solarr/routes/{resolve,quality}.py`, `src/solarr/cli.py` | `MediaTypeDescriptor.acquisition_enabled`, `Runtime.media_types`, opt-out gates across sweep/RSS/upgrades/judge, offline CLI domain wiring |
| `src/solarr/native.py`, `src/solarr/api_models.py`, `src/solarr/routes/{quality,library}.py`, `packages/cli/src/solarr_cli/{parser,bodies,server}.py`, `src/solarr/cli.py`, `frontend/src/features/formats-page.tsx`, `src/solarr/openapi.json`, `packages/sdk-python/`, `frontend/src/api/generated/`, `docs/changelog/audiobook-catalog.md` (new) | Expose profile `domain`, reserve `default-audiobook`, `/media-kinds` metadata, candidate audiobook fields, CLI `--domain`, `FormatsPage` video-domain badge fix, regenerated clients, PR 3A changelog |
| `src/solarr/storage/migrations/versions/0064_manual_import_journal.py` (new), `src/solarr/storage/import_journal.py`, `src/solarr/import_publication.py`, `src/solarr/unit_import.py`, `src/solarr/manual_import.py`, `src/solarr/routes/manual_import.py`, `packages/cli/src/solarr_cli/commands.py`, `docs/adr/0091-multi-file-item-assets.md`, `docs/state-machines.md` | `import_unit_journals.inventory_json` (`0064`), per-part non-overwriting `os.link` publication, manual journal reconciliation & `releasing`/`waiting` branches, media-blind multi-part `ManualImportService`, `paths` grouped preview/import |
| `frontend/src/api/{reads,mutations,queries}.ts`, `frontend/src/i18n/{host-words.ts,message-manifest.ts,catalogs/**}`, `frontend/src/features/{add-page,target-page,target-header,target-items,target-actions,wanted-page,calendar-page,bulk-edit,filters,profiles-page,profile-starts,naming-page,import-groups,import-page,import-add}.tsx` | Audiobook discovery/library/naming UI, `incomplete` indicator + missing-part exclusion from "On disk", domain-scoped profiles & bulk edit, `acquisition_enabled` UI gating, multi-part manual import UI with local attention-group selection |
| `tests/test_audiobook_e2e.py` (new), `docker/web-verify/specs/run.mjs`, `docs/changelog/audiobook-manual-import.md` (new), `docs/architecture.md` | End-to-end milestone test, focused browser checks, PR 3B changelog, architecture doc update |

---

### Task 1 (PR 3A): Additive `solarr-plugin-api` metadata contract & backward-compatible metadata storage

**Files:**
- Modify: `packages/plugin-api/src/solarr_plugin_api/metadata_provider.py`
- Modify: `packages/plugin-api/src/solarr_plugin_api/__init__.py`
- Modify: `src/solarr/storage/metadata.py`
- Create: `packages/plugin-api/tests/test_metadata_provider.py` (new)
- Create: `tests/test_metadata_storage.py` (new)
- Modify: `tests/test_plugin_channel.py`

**Interfaces:**
- Produces in `solarr_plugin_api`:
  - `MetadataKind.AUDIOBOOK = "audiobook"`
  - `MetadataCredit(role: str, name: str)` (frozen dataclass, `non_blank` validation)
  - `MetadataCollection(title: str, identifier: MetadataIdentifier, position: str = "")`
  - `MetadataCandidate(..., authors: tuple[str, ...] = (), narrators: tuple[str, ...] = (), abridged: bool | None = None)`
  - `MetadataResult(..., credits: tuple[MetadataCredit, ...] = (), publisher: str = "", release_date: date | None = None, abridged: bool | None = None)`
- Consumed by: Task 2, Task 4, Task 5, Task 7.

- [ ] **Step 1: Write failing tests**
  - `packages/plugin-api/tests/test_metadata_provider.py` (new): `test_audiobook_metadata_models_validate_and_default` (constructs all new fields; blank credit raises `ValueError`; non-`SERIES` `MetadataResult` with `episodes` raises `ValueError`).
  - `tests/test_metadata_storage.py` (new): `test_target_metadata_round_trips_audiobook_fields_and_reads_legacy_rows` (persists/reads full audiobook `MetadataResult`, plus raw pre-Plan-3 JSON row missing new keys and `collection.position` deserializes cleanly).
  - `tests/test_plugin_channel.py`: `test_plugin_results_round_trips_audiobook_candidate_and_result` (`encode_result`/`decode_result` with `strict=True`, `warnings="error"`).

- [ ] **Step 2: Verify RED**
  - Run: `uv run pytest packages/plugin-api/tests/test_metadata_provider.py tests/test_metadata_storage.py tests/test_plugin_channel.py -k "audiobook or legacy" -v`

- [ ] **Step 3: Implement contract additions and metadata storage codec**
  - Update `metadata_provider.py` & `__init__.py` (reject `episodes` whenever `self.kind is not MetadataKind.SERIES`).
  - Update `src/solarr/storage/metadata.py` (`_RESULT_KEYS`, `_CREDIT_KEYS`, `collection.position`, defaulting missing keys on legacy rows before `_object` validation).

- [ ] **Step 4: Verify GREEN**
  - Run: `uv run pytest packages/plugin-api/tests tests/test_metadata_storage.py tests/test_plugin_channel.py tests/test_metadata_summaries_cache.py tests/test_architecture.py -v && uv run ty check && uv run ruff check`

- [ ] **Step 5: Commit**
  - `git commit -m "feat(plugin-api): add audiobook metadata contract fields and storage codec"`

---

### Task 2 (PR 3A): Built-in Audible public catalog provider & multi-region lookup fallback

**Files:**
- Create: `src/solarr/builtins/audible.py` (new)
- Create: `src/solarr/builtins/_audible.py` (new)
- Modify: `pyproject.toml` (`audible = "solarr.builtins.audible:definition"` under `solarr.metadata_providers`)
- Modify: `src/solarr/default_sources.py` (add `("audible", "Audible", "org.solarr.audible", False)` to `_SOURCES`)
- Modify: `src/solarr/metadata.py` (`resolve_with_provider` iterates capable keys until one returns non-`None`)
- Create: `tests/test_audible_provider.py` (new)
- Modify: `tests/test_default_sources.py`

**Interfaces:**
- Produces: `org.solarr.audible` (`capabilities = frozenset({"probe", "lookup", "search", "audiobook", "audible"})`; config: `region` in `com|co.uk|ca|com.au|de|fr|it|es|co.jp|in|com.br` default `"com"`, optional `base_url`, `timeout` default `"10"`). Emits `MetadataIdentifier("audible", f"{region}:{asin}")`; `lookup()` accepts `f"{region}:{asin}"` (returning `None` for another region) or bare `asin`.
- Produces in `src/solarr/metadata.py`: `resolve_with_provider` tries each capable key in order, returning the first `(key, result)` with `result is not None` (or `(keys[0], None)` when none match).

- [ ] **Step 1: Write failing tests**
  - `tests/test_audible_provider.py` (new):
    - `test_audible_search_maps_candidates_and_skips_podcasts`
    - `test_audible_lookup_maps_full_recording_metadata` (scales 0–5 rating → 0–10, picks largest `product_images`, maps `series` + `sequence`, `contributors`, `format_type`, `category_ladders`)
    - `test_audible_lookup_respects_region_prefix_and_ignores_non_audiobook_kinds`
    - `test_audible_probe_reports_reachability` & `test_audible_rejects_invalid_region_and_bad_base_url`
    - `test_resolve_with_provider_falls_through_to_matching_region_instance` (`com` first, `de` second, looking up `audible:de:B00DE12345` returns `("audible-de", result)`)
  - `tests/test_default_sources.py`: verify `audible` is added on new hosts and untouched on already-offered hosts.

- [ ] **Step 2: Verify RED**
  - Run: `uv run pytest tests/test_audible_provider.py tests/test_default_sources.py -v`

- [ ] **Step 3: Implement provider, entry point, `_SOURCES`, and lookup fallback**
  - Mirror `src/solarr/builtins/tvmaze.py` / `_tvmaze.py` using `_metadata_http.py` and `_http.require_http_url` (zero `solarr` core imports).
  - Refresh editable entry-point metadata (`uv pip install --no-deps -e .` if needed).

- [ ] **Step 4: Verify GREEN**
  - Run: `uv run pytest tests/test_audible_provider.py tests/test_default_sources.py tests/test_plugins.py tests/test_plugin_discovery_concurrency.py tests/test_architecture.py -v && uv run ty check && uv run ruff check`

- [ ] **Step 5: Commit**
  - `git commit -m "feat(builtins): add keyless Audible catalog provider and multi-region lookup fallback"`

---

### Task 3 (PR 3A): Audiobook quality domain, `.m4b` chapters/ASIN probing, Organize `folder_depth`, and Plan 2 poll-loop guards

**Files:**
- Modify: `src/solarr/quality.py`
- Modify: `src/solarr/media_info.py`
- Modify: `src/solarr/import_publication.py`
- Modify: `src/solarr/acquisition_import.py`
- Modify: `src/solarr/file_organization.py` & `src/solarr/api.py`
- Modify: `src/solarr/compat/importers.py` (filter profile recovery by `VIDEO_DOMAIN`)
- Modify: `tests/test_quality.py`, `tests/test_media_info.py`, `tests/test_import_journal.py`, `tests/test_multi_file_import.py`, `tests/test_file_organization.py`, `tests/test_compat_quality_surface.py`

**Interfaces:**
- Produces in `src/solarr/quality.py`:
  - `AUDIOBOOK_DOMAIN = "audiobook"`
  - `AUDIOBOOK_DEFINITIONS` (`unknown`, `mp3-low`, `mp3-standard`, `mp3-high`, `aac-standard`, `m4b-standard`, `m4b-high`, `flac`, `domain=AUDIOBOOK_DOMAIN`)
  - `DEFAULT_AUDIOBOOK_PROFILE_KEY = "default-audiobook"`, `DEFAULT_AUDIOBOOK_PROFILE`, `QualityCatalog.default()` with both `"video"` and `"audiobook"`
  - `grade_audio_facts(facts: MediaFacts | None, path: Path) -> str`
- Produces in `src/solarr/media_info.py`:
  - `MediaFacts.chapters: int = 0` (`MEDIA_INFO_REVISION` stays `2`; populated in `read_probe` from `document.get("chapters")`; `FfprobeReader.read` passes `-show_chapters`)
  - `_kept_tags` aliases `"audible_asin"` and `"cdek"` → `"asin"` (`"asin"` is already kept for iTunes `----` `ASIN` atoms)
- Fixes in `src/solarr/import_publication.py` & `src/solarr/acquisition_import.py`:
  - `begin()`: refuses any `part.source` where `os.lstat(part.source)` is not `S_ISREG` (symlinks, directories, FIFOs) before creating a journal entry or staging (keeping recorded-symlink destination replacement intact).
  - `stage()` & `_revalidate()`: when `os.lstat(part.source)` and `os.lstat(part.destination)` are both `S_ISREG` and share `(st_dev, st_ino)` (no symlink following), fsync `part.destination` via `O_NOFOLLOW` and record its `PartIdentity` without copying; in `_revalidate`, check `_look(part.staged) == part.identity` only when `self._step(entry, part) != "placed"`, so `publish()` reaches `retiring` and `retire()` reaches `done` with zero copies.
  - `acquisition_import.py` (`_import_each` pack pre-stage loop): checks `self.units.refuse_held(target, keys)` and skips files already placed intact by this acquisition before adding to `needs_copy`.
- Fixes in `src/solarr/file_organization.py` & `src/solarr/api.py`:
  - Single-file Organize resolves destinations via `classifier_for(module).unit_layout(items, ImportUnit((UnitPart(source_path, "primary"),)), facts)` and forwards `folder_depth=len(layout.target_folder.parts)` to `import_destination` (both for `states_media` and destination resolution).

- [ ] **Step 1: Write failing tests**
  - `tests/test_quality.py`: `test_quality_catalog_default_exposes_video_and_audiobook_domains`, `test_grade_audio_facts_ranks_flac_m4b_aac_and_mp3_bitrates`.
  - `tests/test_media_info.py`:
    - `test_read_probe_extracts_chapters_and_normalizes_m4b_asin_aliases` (`chapters`, `ASIN`/`audible_asin`/`CDEK`, legacy JSON without `chapters` defaults to `0`, `MEDIA_INFO_REVISION == 2`).
    - `test_ffprobe_reads_real_m4b_with_itunes_freeform_asin_atom_and_chapters`: builds a real `.m4b` with chapters using `ffmpeg` and writes a genuine MP4 iTunes `----` freeform `com.apple.iTunes` `ASIN` atom; asserts `facts.video is None`, `facts.audio`, `facts.chapters >= 1`, and `dict(facts.tags)["asin"] == "B002V02KPU"`.
  - `tests/test_import_journal.py` & `tests/test_multi_file_import.py`:
    - `test_begin_refuses_symlink_and_directory_sources_before_staging` (symlink source, directory/FIFO source, positive control on regular source, recorded-symlink destination replacement still works).
    - `test_already_in_place_regular_file_publishes_to_done_without_copying_when_link_fails` (`os.link` raises `EPERM`; reaches `done` with 0 copies).
    - `test_pack_pre_stage_does_not_recopy_held_or_already_placed_files_across_three_polls` (3-poll copy counter + positive control).
  - `tests/test_file_organization.py`:
    - `test_organize_single_file_with_multi_segment_target_folder_previews_unchanged` (synthetic 3-segment `ContentClassifier`; already-filed file previews `unchanged`).

- [ ] **Step 2: Verify RED**
  - Run: `uv run pytest tests/test_quality.py tests/test_media_info.py tests/test_import_journal.py tests/test_multi_file_import.py tests/test_file_organization.py -k "audiobook or m4b or already_in_place or pack_pre_stage or multi_segment or symlink_and_directory" -v`

- [ ] **Step 3: Implement changes across `quality.py`, `media_info.py`, `import_publication.py`, `acquisition_import.py`, `file_organization.py`, `api.py`, and `compat/importers.py`**

- [ ] **Step 4: Verify GREEN + mutation checks**
  - Run: `uv run pytest tests/test_quality.py tests/test_media_info.py tests/test_import_journal.py tests/test_multi_file_import.py tests/test_file_organization.py tests/test_file_organization_safety.py tests/test_compat_quality_surface.py -v && uv run ty check && uv run ruff check`
  - Mutation check: verify dropping the `_revalidate` `"placed"` branch or the pack `refuse_held` check fails its new test at the owning assertion.

- [ ] **Step 5: Commit**
  - `git commit -m "feat(audiobook): add audio quality domain, m4b probing, organize folder depth, and poll-loop guards"`

---

### Task 4 (PR 3A): Empty-brace cleanup, `NamingScheme.metadata_folder`, extended `ContentClassifier`, and `AudiobookModule`

**Files:**
- Modify: `src/solarr/media/_naming.py`
- Modify: `src/solarr/naming.py`
- Modify: `src/solarr/media/{movie,tv}.py` (implement `NamingScheme.metadata_folder` delegating to their existing `folder_name` helper)
- Modify: `src/solarr/media/content.py`
- Create: `src/solarr/media/audiobook.py` (new)
- Modify: `src/solarr/media/__init__.py`
- Modify: `src/solarr/manual_import.py` (re-export `TitleReading` from `solarr.media.content`)
- Modify: `tests/test_architecture.py` (add `"media/audiobook.py"` to `MEDIA_TYPE_SOURCES`)
- Modify: `tests/test_media_naming_templates.py`
- Create: `tests/test_audiobook_module.py` (new)

**Interfaces:**
- Produces in `src/solarr/media/_naming.py`:
  - `_STRANDED` matches `\{\x01\}` alongside stranded separators and `_tidy` strips empty `{\x01}` — so `{{{Narrator}}}` renders `{Scott Brick}` when non-empty, `""` (no empty `{}` or trailing space) when empty, `{{Narrator}}` stays literal `{Narrator}`, and `TOKEN` needs no new capture groups.
  - `NamingScheme.metadata_folder(self, values: Mapping[str, str], metadata: MetadataResult) -> str` replaces `folder_name` on `NamingScheme` (Movie and TV keep `folder_name` as their own internal helper; `NamingService.metadata_folder` delegates directly).
- Produces in `src/solarr/media/content.py`:
  - `TitleReading(title: str, year: int | None)` (moved from `manual_import.py` so media modules never import upward).
  - Extends `ContentClassifier` (with video defaults on `VideoContentClassifier` so Movie/TV need no edits; update any test fake that didn't subclass `VideoContentClassifier`):
    - `content_suffixes: frozenset[str]` (`VIDEO_SUFFIXES` default)
    - `group_manual_files(self, root: Path, files: Sequence[Path]) -> tuple[ImportUnit, ...]` (pure path/folder grouping, zero file-content IO)
    - `order_unit_parts(self, unit: ImportUnit, facts: Mapping[Path, MediaFacts]) -> ImportUnit` (refines part order from probed `(disc, track)` tags at preview/run; identity default for video)
    - `unmatched_title_reading(self, root: Path, unit: ImportUnit) -> TitleReading | None` (path/folder only at scan)
    - `grade_manual_unit(self, unit: ImportUnit, reading: ReleaseReading | None, facts: Mapping[Path, MediaFacts]) -> tuple[str, Revision]` (video uses `reading`; audiobook uses `grade_audio_facts` + `Revision()`)
- Produces in `src/solarr/media/audiobook.py`:
  - `AUDIO_SUFFIXES = frozenset({".m4b", ".m4a", ".mp3", ".flac", ".ogg", ".opus", ".aac", ".wma", ".wav", ".aiff", ".aif"})`
  - `AUDIOBOOK_NAMING` (fields: `author_folder`=`{Author}`, `series_folder`=`{Series}`, `book_folder`=`{Book Title} {{{Narrator}}}`, `series_book_folder`=`{Series Position:00} - {Book Title} {{{Narrator}}}`, `single_file`=`{Book Title}`, `part_file`=`{Part:00} - {Book Title}`, plus `CLEANING_FIELDS`)
  - `AudiobookEdition`, `AudiobookRecord` (validates non-empty `editions`, exactly one `is_default=True`, distinct item keys; no redundant `publisher` column — `target_metadata` owns publisher)
  - `AudiobookReleaseReader` (`domain = AUDIOBOOK_DOMAIN`, matches audio folder/filename paths for `ClaimCoordinator` in manual import; ignores video releases) & `DEFAULT_AUDIOBOOK_READER`
  - `AudiobookModule` (`HostMediaModule` + `ContentClassifier`, `PRESENTATION_KIND = "audiobook"`, `feed_categories = (3030,)`)

- [ ] **Step 1: Write failing tests**
  - `tests/test_media_naming_templates.py`: `test_braced_token_wrapper_renders_braces_only_when_non_empty` (`{Book Title} {{{Narrator}}}` → `"Dune {Scott Brick}"` vs `"Dune"`, `{{Narrator}}` literal, `{{{Narrator}}` raises `NamingTemplateError`).
  - `tests/test_audiobook_module.py` (new):
    - `test_audiobook_naming_matches_audiobookshelf_layout` (series + narrator, fractional `"1.5"` position, standalone with/without narrator, `part_file` requiring `{Part}`).
    - `test_audiobook_classifier_groups_and_orders_chapters_naturally_and_refines_with_tags` (`Disc 1/1.mp3..10.mp3`, `Disc 2/1.mp3`, `order_unit_parts` with `(disc, track)` tags, ignores `cover.jpg`/`metadata.json`, flags multi-book `.m4b` transfer as `AMBIGUOUS`).
    - `test_audiobook_classifier_valid_probe_rejects_audio_less_files`.
    - `test_audiobook_module_presentations_monitoring_and_manual_matching` (`presentations`, `expand`, `lost_file_monitoring`, `library_facts`, `ClaimCoordinator` path matching via `AudiobookReleaseReader`, `unmatched_title_reading`, `grade_manual_unit`).

- [ ] **Step 2: Verify RED**
  - Run: `uv run pytest tests/test_media_naming_templates.py tests/test_audiobook_module.py -v`

- [ ] **Step 3: Implement `_naming.py`, `naming.py`, `content.py`, `audiobook.py`, and update `movie.py`/`tv.py`/`test_architecture.py`**

- [ ] **Step 4: Verify GREEN**
  - Run: `uv run pytest tests/test_media_naming_templates.py tests/test_audiobook_module.py tests/test_architecture.py tests/test_manual_import.py -v && uv run ty check && uv run ruff check`

- [ ] **Step 5: Commit**
  - `git commit -m "feat(media): add AudiobookModule, ABS naming, empty-brace cleanup, and ContentClassifier manual hooks"`

---

### Task 5 (PR 3A): Audiobook SQLite schema, migration `0063`, triggers, `LibraryStore` adapter & `LibraryWriteService`

**Files:**
- Modify: `src/solarr/storage/schema.py`
- Create: `src/solarr/storage/migrations/versions/0063_audiobook_catalog.py` (new)
- Modify: `src/solarr/storage/{database,details}.py`
- Modify: `src/solarr/library_writes.py`
- Modify: `src/solarr/discovery.py` (`KindBinding.disambiguated_folder` optional callback so `DiscoveryService` stays ASIN-blind)
- Modify: `src/solarr/events.py` (widen `TargetAdded.record` to include `AudiobookRecord`)
- Modify: `tests/test_target_revisions.py`, `tests/test_library_module_cache.py`, `tests/test_storage.py`, `tests/test_library_writes.py`, `tests/test_readmodel.py`

**Interfaces:**
- Migration `0063_audiobook_catalog` (`down_revision = "0062_import_unit_journal"`):
  - Child-first drop-if-exists before create (idempotent on interrupted re-run):
    - `audiobook_targets(target_id PK FK->library_targets.id CASCADE, title, year, series_name, series_position)`
    - `audiobook_authors(id PK, target_id FK->audiobook_targets.target_id CASCADE, name, position)`
    - `audiobook_editions(item_id PK FK->media_items.id CASCADE, language, abridged, runtime_minutes, release_date, audible_asin, audible_region, is_default)` + index on `(audible_region, audible_asin)`
    - `audiobook_edition_narrators(id PK, item_id FK->audiobook_editions.item_id CASCADE, name, position)`
  - Triggers created after tables: counter 1 (`catalog_generation` `id=1`) AND counter 6 (`target_revisions`, stamping both `OLD` and `NEW` on `UPDATE`, joining `media_items`/`library_targets` per `0051`) on all 4 tables.
  - `downgrade()`: refuses before DDL if any `audiobook_targets` row exists; otherwise drops triggers and the 4 tables.
- `LibraryStore` (`src/solarr/storage/database.py`): registers `"audiobook"` → `self.audiobook_module`, implements `_add_audiobook(session, record)`, `replace_audiobook`, `_replace_audiobook`, `remove_audiobook` (via `_drop_target_facts`), keyed read `_read_audiobook`, and whole-owner read returning `(row_id, record)` for the incremental `CATALOG`/`TARGET_REVISIONS` cache.
- `LibraryWriteService` (`src/solarr/library_writes.py`):
  - Widens `_commit` `RecordT` to `MovieRecord | TvRecord | AudiobookRecord` and passes `expected_domain` into `QualityProfileStore._assign` for **every** media kind (movie, series, audiobook).
  - `add_audiobook(...) -> AudiobookRecord` (stable default edition key `"default"`), `refresh_audiobook` (refuses mismatched `(region, asin)`, updates default edition while preserving explicit secondary editions), `held("audiobook", identifiers)`.
- Folder collision disambiguation (`discovery.py` + `storage/details.py`):
  - `TargetDetailStore.path_in_use(path) -> bool`; `KindBinding` gains optional `disambiguated_folder: Callable[[MetadataResult], str] | None = None` (audiobook appends ` [{region}-{asin}]` to the leaf segment when the default path is already in use; movies/TV pass `None` and stay unchanged).

- [ ] **Step 1: Write failing tests**
  - `test_migration_0063_upgrade_idempotent_and_refuses_lossy_downgrade`.
  - Seed audiobook fixture rows in `tests/test_target_revisions.py` (all 4 tables in `WATCHED`) and `tests/test_library_module_cache.py` (`"audiobook_"` prefix invalidates only `"audiobook"` cache; held-vs-fresh comparison).
  - `test_library_writes_add_refresh_and_folder_disambiguation`: identical/omitted narrators, US vs. DE regions, abridged vs. unabridged get distinct targets and non-colliding folders; explicit secondary edition survives `refresh_audiobook`; mismatched ASIN/region refresh is refused; cross-domain `add_movie` (audiobook profile) and `add_audiobook` (video profile) both raise `ValueError`.
  - `test_removing_nested_audiobook_folder_leaves_sibling_and_parent_targets_untouched` (`Frank Herbert/Dune` vs `Frank Herbert/Dune/01 - Dune`).

- [ ] **Step 2: Verify RED**
  - Run: `uv run pytest tests/test_storage.py tests/test_library_writes.py tests/test_target_revisions.py tests/test_library_module_cache.py -k "audiobook or 0063 or nested" -v`

- [ ] **Step 3: Implement schema, `0063`, `LibraryStore`, `LibraryWriteService`, `events.py`, and `KindBinding` collision fallback**

- [ ] **Step 4: Verify GREEN**
  - Run: `uv run pytest tests/test_storage.py tests/test_library_writes.py tests/test_target_revisions.py tests/test_library_module_cache.py tests/test_readmodel.py -v && uv run ty check && uv run ruff check`

- [ ] **Step 5: Commit**
  - `git commit -m "feat(storage): add audiobook catalog tables, migration 0063, and domain-checked writes"`

---

### Task 6 (PR 3A): Search/acquisition opt-out & host composition

**Files:**
- Modify: `src/solarr/media_types.py`
- Modify: `src/solarr/api.py`
- Modify: `src/solarr/routes/kernel.py` (expose `media_types: MediaTypeRegistry` on `Runtime`)
- Modify: `src/solarr/rss_sync.py` (accept all modules + `acquisition_enabled: Callable[[str], bool]`; filter `FeedRequest` categories by `acquisition_enabled`, leave `ClaimCoordinator` unchanged so `3030` stays known, and filter claims by `acquisition_enabled(claim.target.owner)` **before** `len(targets) != 1`)
- Modify: `src/solarr/search_sweep.py` (skip `unmet` items whose `target.owner not in modules`)
- Modify: `src/solarr/upgrades.py` (skip opted-out owners in `UpgradeService.run()`)
- Modify: `src/solarr/acquisition_judging.py` (gate `ReleaseJudge.resolve` on `acquisition_enabled(target.owner)` — this automatically covers `candidates`, `grab`, `start`, and `SearchOperationCoordinator.submit` before any operation row is reserved!)
- Modify: `src/solarr/routes/{resolve,quality}.py` (use `host.media_types.modules()`)
- Modify: `src/solarr/cli.py` (wire `AUDIOBOOK_DOMAIN` / `AUDIOBOOK_NAMING` / `audiobook_module` across offline `reader_for`, `profiles.registry.definitions`, `_resolve`, and importer `NamingService`)
- Create: `tests/test_audiobook_host.py` (new)
- Modify: `tests/test_format_kinds.py` (update line 81 exact media-kind assertion)

**Interfaces:**
- Produces in `src/solarr/media_types.py`:
  - `BUILTIN_OWNERS = ("movie", "tv", "audiobook")`
  - `MediaTypeDescriptor.acquisition_enabled: bool = True`
  - `MediaTypeRegistry.acquirable_modules() -> tuple[HostMediaModule, ...]`
  - `MediaTypeRegistry.acquisition_enabled_for(owner: str) -> bool`

- [ ] **Step 1: Write failing tests in `tests/test_audiobook_host.py` (new)**
  - `test_search_sweep_upgrade_run_and_rss_sync_skip_audiobooks_and_isolate_category_3030`: adds monitored *Dune* movie + monitored *Dune* audiobook; runs `SearchSweep.run()`, mixed `UpgradeService.run()`, and `RssSync.run()` fed with releases in `(3030,)`, `(3000, 3030)`, `(5070,)`, `(8010,)`, and `()` (uncategorized *Dune* movie):
    - RSS requests only `(2000, 5000)` (never `3030`).
    - Unsolicited `3030` and `3000+3030` *Dune* releases produce zero video claims.
    - `5070`, `8010`, and uncategorized `()` *Dune* movie releases still match and grab the movie (audiobook claims filtered before `len(targets) != 1`).
    - Mixed `UpgradeService.run()` and `SearchSweep.run()` skip the audiobook without failing.
  - `test_direct_search_candidates_grab_and_operations_refuse_opted_out_media_type`: `POST /api/v1/acquisitions`, `POST /api/v1/search-operations`, and `GET /api/v1/releases` for an audiobook return **HTTP 422** and persist **zero** `search_operations` or `acquisitions` rows.
  - `test_audiobook_targets_and_profiles_never_leak_to_sonarr_or_radarr_compat`: zero audiobook entries on `/sonarr/api/v3` and `/radarr/api/v3`, zero `compat_resource_ids` allocated.

- [ ] **Step 2: Verify RED**
  - Run: `uv run pytest tests/test_audiobook_host.py -v`

- [ ] **Step 3: Implement opt-out gates and host/CLI wiring**

- [ ] **Step 4: Verify GREEN**
  - Run: `uv run pytest tests/test_audiobook_host.py tests/test_search_sweep.py tests/test_rss_sync.py tests/test_upgrades.py tests/test_compat_reads.py tests/test_format_kinds.py tests/test_architecture.py -v && uv run ty check && uv run ruff check`

- [ ] **Step 5: Commit**
  - `git commit -m "feat(host): register audiobook media type with acquisition opt-out"`

---

### Task 7 (PR 3A): Expose profile `domain`, `/media-kinds` metadata, `FormatsPage` video-domain fix, CLI/SDK sync & `0063` snapshot check

**Files:**
- Modify: `src/solarr/native.py`, `src/solarr/api_models.py`, `src/solarr/routes/{quality,library}.py`
- Modify: `packages/cli/src/solarr_cli/{parser,bodies,server}.py`, `src/solarr/cli.py`
- Modify: `frontend/src/features/formats-page.tsx` & `frontend/src/features/formats-page.test.tsx` (pass video-domain kinds as `knownKinds` for default scope & restriction-badge suppression, keeping the full host kind list for the scope picker so registering `"audiobook"` in PR 3A never badges legacy `{"movie", "tv"}` video formats or defaults new/imported formats onto audiobooks!)
- Modify: `frontend/src/i18n/{host-words.ts,message-manifest.ts,catalogs/**}` (add `audiobook` label in `mediaKindKeys`/`kindKeys` so `FormatsPage` scope picker displays `"Audiobooks"` cleanly in PR 3A)
- Regenerate: `src/solarr/openapi.json`, `packages/sdk-python/`, `frontend/src/api/generated/`
- Create: `docs/changelog/audiobook-catalog.md` (new — PR 3A changelog fragment)
- Modify: `tests/test_audiobook_host.py`, `tests/test_cli.py`, `tests/test_cli_operations.py`, `tests/test_cli_sync.py`

**Interfaces:**
- Wire additions (library `TargetRowResponse` stays untouched — clients resolve `quality_domain` and `acquisition_enabled` by `owner` from `/api/v1/media-kinds`):
  - `QualityProfileResponse` & `QualityDefinitionResponse`: add `domain: str` (`GET /api/v1/quality-definitions` returns all domains in catalog order; clients filter by `domain`).
  - `ProfileBody`: add `domain: str | None = None` (create defaults `None` → `"video"`; update defaults `None` → stored profile's domain, refusing mismatched domain with **422**; reserve `default-audiobook` beside `default`).
  - `MediaKindResponse` (`GET /api/v1/media-kinds`): add `presentation_kind: str`, `quality_domain: str`, `acquisition_enabled: bool`.
  - `MetadataCandidateResponse` (`GET /api/v1/metadata/search`): add `authors: list[str]`, `narrators: list[str]`, `abridged: bool | None`.
- CLI additions: `--domain {video,audiobook}` on `solarr quality-profile add` (default `video`) and `update` (optional; preserves stored domain when omitted) across HTTP and offline `--database`.

- [ ] **Step 1: Write failing tests**
  - `tests/test_audiobook_host.py`:
    - `test_quality_profiles_and_definitions_expose_and_preserve_domain`: create `"audiobook"` profile, `GET` definitions returns both domains, `PUT` omitting `domain` preserves `"audiobook"`, `PUT` changing `domain` returns **422**, key `"default-audiobook"` reserved (**422**), cross-domain assignment returns **422**.
    - `test_media_kinds_and_metadata_search_expose_audiobook_fields`: `GET /api/v1/media-kinds` and `GET /api/v1/metadata/search?query=Dune&kind=audiobook`.
  - `tests/test_cli_operations.py` & `tests/test_cli.py`: `test_cli_quality_profile_audiobook_domain_round_trip` (HTTP + `--database`).
  - `frontend/src/features/formats-page.test.tsx`: `test_formats_page_does_not_badge_video_domain_formats` (legacy `["movie", "tv"]` format shows no badge; `"movie"`-only or `"audiobook"`-only shows its badge; new/imported formats default to `["movie", "tv"]`, not `"audiobook"`).

- [ ] **Step 2: Verify RED**
  - Run: `uv run pytest tests/test_audiobook_host.py tests/test_cli_operations.py tests/test_cli.py -k "domain or media_kinds" -v && ./node_modules/.bin/vp -C frontend run test -- src/features/formats-page.test.tsx`

- [ ] **Step 3: Implement API/CLI updates, `formats-page.tsx` fix, client regeneration, and PR 3A changelog**
  - Regenerate:
    - `uv run python tools/export_native_openapi.py`
    - `uv run python tools/generate_python_sdk.py`
    - `./node_modules/.bin/vp -C frontend run generate:api`

- [ ] **Step 4: Verify GREEN + PR 3A production snapshot qualification (`0063`)**
  - Run full PR 3A gate: `uv run pytest && uv run ty check && uv run ruff check && uv run ruff format --check . && ./node_modules/.bin/vp -C frontend run check && ./node_modules/.bin/vp -C frontend run test`
  - Qualify migration `0063` on a private copy of `.omc/snapshots/latest/solarr.db`: verify `PRAGMA integrity_check`, `foreign_key_check`, zero diffs on existing tables, `uv run python tools/bench_reads.py --base main` (confirming only intentional additive `/quality-profiles` & `/quality-definitions` `domain` keys differ while library/target reads stay byte-identical and query counts match `main`), and `SOLARR_SNAPSHOT=latest uv run pytest -n0 tests/test_snapshot_reads.py`.

- [ ] **Step 5: Commit & open PR 3A**
  - `git commit -m "feat(api,cli,web): expose profile domain, media-kind metadata, and video format scope guard"`

---

### Task 8 (PR 3B): Crash-safe multi-part & audiobook manual import (migration `0064`, journal, backend, API, CLI)

**Files:**
- Create: `src/solarr/storage/migrations/versions/0064_manual_import_journal.py` (new — `down_revision = "0063_audiobook_catalog"`; adds nullable `inventory_json TEXT NULL` on `import_unit_journals` idempotently; downgrade refuses while any open manual entry with `inventory_json IS NOT NULL` exists)
- Modify: `src/solarr/storage/schema.py`, `src/solarr/storage/import_journal.py` (expose `inventory_json: str | None = None` on `JournalEntry` + `is_manual` property)
- Modify: `src/solarr/import_publication.py` (per-part non-overwriting publish rule: when destination is absent, use `os.link(staged, dest)` + unlink staged (`FileExistsError` → `unresolved`); use `os.replace` **only** over a recorded superseded part! Works identically on startup recovery with zero constructor flags)
- Modify: `src/solarr/unit_import.py` (handle manual entries where `entry.inventory_json is not None` in `_commit`, `note`, `finish`, `releasing`, and `waiting()` — recording `ItemFile` from frozen `inventory_json`, skipping acquisition lookups, allowing title removal without files to drop open manual entries, and telling users to repeat the manual import to reconcile an `unresolved` entry)
- Modify: `src/solarr/manual_import.py` (media-blind via `classifier_for(module)`: collect `content_suffixes`, group via `group_manual_files`, block units in truncated folders, match via `ClaimCoordinator`, probe only in `preview`/`run` with bounded budget + `order_unit_parts` + `grade_manual_unit` + ASIN mismatch refusal, publish `len(paths) > 1` through `ImportPublisher` with unique `f"manual:{uuid4().hex}"` key and `check` refusing any superseded part on disk; single-file imports keep `_publish_and_record`)
- Modify: `src/solarr/routes/manual_import.py`, `src/solarr/api_models.py`, `packages/cli/src/solarr_cli/commands.py`
- Modify: `docs/adr/0091-multi-file-item-assets.md` (amendment note for manual journal entries and per-part `os.link` vs `os.replace`), `docs/state-machines.md`
- Regenerate: `src/solarr/openapi.json`, `packages/sdk-python/`, `frontend/src/api/generated/`
- Create: `tests/test_manual_import_audiobook.py` (new)
- Modify: `tests/test_manual_import.py`, `tests/test_import_journal.py`, `tests/test_cli_operations.py`, `tests/test_cli_sync.py`

**Interfaces:**
- Produces in `src/solarr/manual_import.py`:
  - `ScannedPart(path: str, size: int, position: int)`
  - `ScannedFile(..., parts: tuple[ScannedPart, ...] = ())` (`size` is total across parts)
  - `SelectionPreview(..., destinations: tuple[str, ...] = ())` (`destination` stays first primary path)
  - `ImportRequest(path: str, target: LibraryTarget, item_keys: tuple[str, ...], paths: tuple[str, ...] = ())` (when `paths` is omitted for a multi-part audio folder, regroup or refuse rather than importing only chapter 1; normalized duplicate/overlapping paths across requests are rejected)
  - `ImportResult(..., destinations: tuple[str, ...] = ())`
- Wire additions: `ManualImportFileBody.paths: list[str] | None = None`, `ManualImportFileResponse.parts`, `ManualImportPreviewResponse.destinations`, `ManualImportResultResponse.destinations`.

- [ ] **Step 1: Write failing tests in `tests/test_manual_import_audiobook.py` (new) and `tests/test_cli_operations.py`**
  - `test_scan_groups_40_mp3_chapters_without_reading_file_contents_and_blocks_truncated_scan`: asserts zero `read_source` calls during `scan`, ONE `ScannedFile` with 40 naturally ordered `parts` (`cover.jpg`/`metadata.json` excluded), and `blocked` status when `_walk` hits file/depth caps, unreadable folders, or non-UTF-8 entries.
  - `test_preview_and_run_probe_tags_refine_order_grade_quality_and_flag_contradictory_asin`: bounded probe at `preview`/`run`, graceful fallback when `ffprobe` is unavailable, `(disc, track)` reordering, `grade_audio_facts`, refusal on contradictory ASIN.
  - `test_run_imports_single_m4b_and_40_mp3_chapters_preserving_unmanaged_files`: imports `.m4b` and 40-MP3 book into ABS paths beside existing `cover.jpg`/`metadata.json`, verifies 40 `ItemFilePart` rows, untouched unmanaged files, and idempotent `already_imported` repeat.
  - `test_multi_part_manual_import_survives_crash_at_staging_chapter_17_and_pre_commit_without_overwriting`: injects crashes at `staging`, after chapter 17 of `publishing`, after chapter 40 before DB commit, and a foreign file racing into chapter 17 (`FileExistsError` → `unresolved` without overwriting); verifies startup reconciliation (`UnitImports.finish_all`), title removal without files (`releasing`), and Organize blocking while open.
  - `test_run_accepts_custom_paths_group_rejects_overlaps_and_refuses_single_chapter_omission`.
  - `test_cli_manual_import_audiobook_workflow`: `solarr manual-import scan`, `preview`, `run` over HTTP.

- [ ] **Step 2: Verify RED**
  - Run: `uv run pytest tests/test_manual_import_audiobook.py -v`

- [ ] **Step 3: Implement migration `0064`, per-part `os.link` publication, `unit_import` manual branches, `manual_import.py`, routes, docs, and client regeneration**

- [ ] **Step 4: Verify GREEN + mutation checks**
  - Run: `uv run pytest tests/test_manual_import.py tests/test_manual_import_audiobook.py tests/test_import_journal.py tests/test_cli_sync.py tests/test_cli_operations.py tests/test_architecture.py -v && uv run ty check && uv run ruff check`
  - Mutation check: mutate the absent-destination `os.link` non-overwrite check and the truncated-scan blocker in a scratch copy and confirm their tests fail at the owning assertions.

- [ ] **Step 5: Commit**
  - `git commit -m "feat(manual-import): add journaled multi-part manual import via ContentClassifier"`

---

### Task 9 (PR 3B): Frontend catalog, settings, profile domains & `incomplete` file UI

**Files:**
- Modify: `frontend/src/api/{reads.ts,mutations.ts,queries.ts}`
- Modify: `frontend/src/i18n/{host-words.ts,message-manifest.ts,catalogs/**}`
- Modify: `frontend/src/features/filters.tsx`
- Modify: `frontend/src/features/add-page.tsx`
- Modify: `frontend/src/features/{target-page,target-header,target-items,target-actions}.tsx`
- Modify: `frontend/src/features/{wanted-page,calendar-page}.tsx`
- Modify: `frontend/src/features/bulk-edit.tsx`
- Modify: `frontend/src/features/{profiles-page,profile-starts}.tsx`
- Modify: `frontend/src/features/naming-page.tsx`
- Modify: `frontend/src/features/{add-page,library-page,target-page,bulk-edit,naming-page,settings}.test.tsx` (plus focused tests for `target-items` incomplete display, `wanted-page` opt-out, and `profiles-page` domain selector)

**Interfaces:**
- Consumes `/api/v1/media-kinds` (`id`, `presentation_kind`, `quality_domain`, `acquisition_enabled`) via `mediaKindMetaQuery()` (keeping owner IDs distinct from presentation kinds for `KindFilter`), `QualityProfileResponse.domain`, `QualityDefinitionResponse.domain`, `MetadataCandidateResponse.{authors, narrators, abridged}`, and `ItemFileResponse.{incomplete, parts}`.

- [ ] **Step 1: Write failing frontend tests**
  - `add-page.test.tsx`: shows audiobook authors, narrators, abridged/unabridged; filters profiles to `"audiobook"` domain (with empty-profile guidance when none exist); omits *Search now* when `!acquisitionEnabled`; links Audible URL.
  - `target-items` test: `incomplete: true` with 39 present + 1 missing primary part renders `"Incomplete"` + missing primary count, gives `soleItem` panel attention tone, excludes missing parts from `sizeOnDisk` ("On disk"), and marks missing parts `"Missing"` in `ItemFileDetail`.
  - `wanted-page` test: hides/disables row and bulk search controls for targets whose owner has `acquisitionEnabled === false`, and handles mixed movie+audiobook selections.
  - `profiles-page` test: domain selector + audiobook starting points on create (switching domain resets groups/cutoff), domain locked on edit, non-video definitions omit resolutions.
  - `bulk-edit.test.tsx`: mixed movie+audiobook selection disables profile assignment with clear reason while allowing monitored toggle.
  - `naming-page.test.tsx`: renders `"Audiobook"` naming scheme tab with all fields and ABS examples.

- [ ] **Step 2: Verify RED**
  - Run: `./node_modules/.bin/vp -C frontend run test`

- [ ] **Step 3: Implement frontend changes**
  - Update `reads.ts`, `mutations.ts`, `queries.ts`, i18n catalogs, and all feature components listed above (keeping `DESIGN.md` semantic text, focus management, and `soleItem` rules).

- [ ] **Step 4: Verify GREEN**
  - Run: `./node_modules/.bin/vp -C frontend run check && ./node_modules/.bin/vp -C frontend run test`

- [ ] **Step 5: Commit**
  - `git commit -m "feat(web): add audiobook catalog UI, profile domains, opt-out gating, and incomplete file display"`

---

### Task 10 (PR 3B): Frontend multi-part manual import UI

**Files:**
- Modify: `frontend/src/api/mutations.ts` (`manualImportBody` forwards `paths` when present)
- Modify: `frontend/src/features/import-groups.ts`
- Modify: `frontend/src/features/{import-page,import-add}.tsx`
- Modify: `frontend/src/features/import-page.test.tsx`

**Interfaces:**
- Consumes `ManualImportFileResponse.parts`, `ManualImportPreviewResponse.destinations`, `ManualImportResultResponse.destinations`, and `ManualImportFileBody.paths`.
- Local attention-group selection: loose unmatched/ambiguous rows inside an attention group can be checked locally within that group and matched together as one multi-part unit in `MatchEditor` (submitting their ordered `paths` to preview/run), without adding global cross-rescan `groupPicks` state.

- [ ] **Step 1: Write failing tests in `frontend/src/features/import-page.test.tsx`**
  - `test_displays_grouped_40_part_audiobook_unit_and_sends_paths_on_import`: shows `"40 files"`, summed size, bounded part list in `FileDetail`, and sends all 40 `paths` through `manualImportBody` on Import.
  - `test_allows_grouping_loose_audio_files_in_attention_group_onto_one_edition`: checks 3 unmatched audio files inside one attention group, matches them together to an audiobook edition, and asserts `previewManualImport` + `runManualImport` receive `paths: [...]`.
  - `test_add_this_title_from_unmatched_audiobook_folder_preserves_settled_rows`.

- [ ] **Step 2: Verify RED**
  - Run: `./node_modules/.bin/vp -C frontend run test -- src/features/import-page.test.tsx`

- [ ] **Step 3: Implement `mutations.ts`, `import-groups.ts`, `import-page.tsx`, and `import-add.tsx`**

- [ ] **Step 4: Verify GREEN**
  - Run: `./node_modules/.bin/vp -C frontend run check && ./node_modules/.bin/vp -C frontend run test && ./node_modules/.bin/vp -C frontend run build`

- [ ] **Step 5: Commit**
  - `git commit -m "feat(web): support multi-part units and attention-group file grouping in manual import"`

---

### Task 11 (PR 3B): End-to-end milestone verification, UI verification & docs

**Files:**
- Create: `tests/test_audiobook_e2e.py` (new)
- Modify: `docker/web-verify/specs/run.mjs` & `tools/ui_verify.py`
- Create: `docs/changelog/audiobook-manual-import.md` (new — PR 3B changelog fragment)
- Modify: `docs/architecture.md`

- [ ] **Step 1: Write end-to-end milestone test (`tests/test_audiobook_e2e.py`)**
  - Real SQLite DB + FastAPI app + stubbed Audible HTTP server:
    1. Discover *Dune* (`GET /api/v1/metadata/search?query=Dune&kind=audiobook`, 2 recordings with different narrators).
    2. Create `"audiobook"` profile and add both recordings via `POST /api/v1/library`.
    3. Manual import a single `.m4b` for recording A and a 40-file MP3 directory (beside unmanaged `cover.jpg` and `metadata.json`) for recording B.
    4. Verify exact Audiobookshelf paths (`Frank Herbert/Dune/01 - Dune {Scott Brick}/...` and `Frank Herbert/Dune/01 - Dune {Full Cast}/...`), untouched unmanaged files, and Organize previewing the `.m4b` as `unchanged` while blocking the 40-part book cleanly.
    5. Restart app on the same DB: verify both targets, all 40 parts, quality, and metadata survive cleanly.
    6. Unlink chapter 17 of recording B → missing-file scan → `incomplete=True` (39 present, 1 missing, stays monitored); restore chapter 17 → rescan → `incomplete=False`.
    7. Verify `SearchSweep`, `UpgradeService.run()`, `RssSync` (including unsolicited `3030` releases), and `/sonarr/api/v3` + `/radarr/api/v3` compat endpoints remain unaffected.

- [ ] **Step 2: Run full backend + frontend suites and static checks**
  - Foreground: `uv run pytest`, `uv run ty check`, `uv run ruff check`, `uv run ruff format --check .`, `./node_modules/.bin/vp -C frontend run check`, `./node_modules/.bin/vp -C frontend run test`, `./node_modules/.bin/vp -C frontend run build`, `uv run pytest -m reads_docs -v`.

- [ ] **Step 3: Focused browser verification (`solarr-ui-verify`)**
  - Add scenarios in `docker/web-verify/specs/run.mjs` / `tools/ui_verify.py` (desktop + phone + keyboard): audiobook Add, `Incomplete` target detail (attention tone, missing-part detail, On disk excludes missing), domain-scoped Quality Profiles, legacy video Formats without spurious badges, Audiobook Naming tab, and 40-part Manual Import + attention-group grouping.

- [ ] **Step 4: Verify migration `0064` on production snapshot copy**
  - Upgrade private copy of `.omc/snapshots/latest/solarr.db` to `0064`, verify `PRAGMA integrity_check`, `foreign_key_check`, and `uv run python tools/bench_reads.py --base main` (zero diffs and unchanged query budgets vs. 3A's `main`).

- [ ] **Step 5: Write PR 3B changelog, update `docs/architecture.md`, commit & open PR 3B**
  - `git commit -m "docs: record audiobook manual import and end-to-end verification"`
