# Requests Title Exploration & Person Pages Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn `/requests/$kind/$namespace/$value` into an exploration hub with horizontal scroll shelves (Cast & Crew, Collection / Book Series, Recommendations / Similar) and a Details & External Links panel, plus dedicated Person pages (`/requests/people/$namespace/$value`) inside `RequestsShell`.

**Architecture:** Approach A adds two on-demand requester-only endpoints (`/explore` and `/people/{namespace}/{value}`) plus a same-origin portrait endpoint (`/people/{namespace}/{value}/image`), backed by optional `TitleExploreProvider` / `PersonMetadataProvider` plugin contracts and cached in the requester's isolated 10-minute `AnswerCache`. `readRequestableTitle` and SQLite `TargetMetadataStore` remain unchanged so Discover Quick-Inspect and hover prefetch stay fast and zero CLS occurs above the fold.

**Tech Stack:** Python 3.12+, FastAPI, Pydantic, `solarr-plugin-api` (zero deps), React 19, TanStack Router, TanStack Query, React Aria Components, Tailwind CSS v4, Lingui, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-31-requests-title-exploration-design.md`

## Global Constraints

- `solarr_plugin_api` stays zero-dependency pure Python; core engine (`src/solarr/requests/`, `src/solarr/plugins/metadata.py`) contains no `if is_tv:` / `if kind == "series":` branches.
- Zero third-party image requests from the browser (ADR-0038); person portraits served from `/api/v1/requests/people/{namespace}/{value}/image` (`image/*`, `Cache-Control: private`), bounded TMDB sizes (`w185` cast, `w342` person hero), sharing the 256 MB requester artwork cache.
- All new endpoints live under `/api/v1/requests` (`_RequestsRoute`, `RequestsUse`, `403 requests_off` when disabled), share the requester 10-minute `AnswerCache`, filter candidates/credits to enabled + allowed media kinds, and restrict `person:<namespace>` lookups to providers covering at least one enabled + allowed kind for the user.
- Do not change `MetadataResult` persistence or `src/solarr/storage/metadata.py`.
- Zero CLS above the fold: `TitleStage`, `SeasonGuide`, `ReleaseDates`, and `EditionDetails` stay driven by `readRequestableTitle`.
- No raw IDs in visible UI text (`identifier-tripwire`): external links read `"IMDb"`, `"TMDB"`, `"TheTVDB"`, `"Audible"`, `"Official website"`.
- Zero document-level horizontal overflow at 320px, 390px, 768px, 1024px, or 1440px.
- Strict typing (`ty check`), `ruff`, Lingui i18n, OpenAPI + TS client + Python SDK sync, and real-browser verification with screenshot inspection.

## Review Focus

- A series opened via TVmaze or TVDB without a TMDB `remoteId` falls back cleanly through TMDB `/find` when TMDB is enabled, and degrades to TVDB/TVmaze cast when TMDB is absent or fails.
- A movie-only requester calling `/api/v1/requests/people/tvdb/...` or `/people/audible/...` (or any requester while audiobooks are switched off) gets `404` with zero outbound provider calls.
- A requester with zero allowed kinds viewing a past request sees cast/crew names as plain text (`namespace=null`, `has_image=false`) instead of dead links or broken images.
- An Audible author/narrator URL that matches 0 non-podcast audiobooks returns `404` rather than caching a synthetic `200` empty page.
- Horizontal scroll strips at 320px and 390px scroll internally without creating document-level horizontal overflow (`scrollWidth <= innerWidth`), and `/requests/people/$namespace/$value` takes precedence over `/requests/$kind/$namespace/$value`.

---

### Task 1: Plugin API Contract & Plugin Runtime/IPC
- [ ] Add frozen dataclasses (`MetadataExternalLink`, `MetadataExploreQuery`, `MetadataCastMember`, `MetadataCrewMember`, `MetadataCollectionDetail`, `MetadataTitleExplore`, `MetadataPersonLookup`, `MetadataPersonCredit`, `MetadataPerson`) and protocols (`TitleExploreProvider`, `PersonMetadataProvider`) in `packages/plugin-api/src/solarr_plugin_api/metadata_provider.py` and re-export in `__init__.py`.
- [ ] Register `explore_title` and `lookup_person` codecs in `src/solarr/plugins/results.py` and `isinstance` guards in `src/solarr/plugins/runtime.py`.
- [ ] Add `explore_title`, `has_person_source`, and `allowed_kinds`-scoped `lookup_person` to `src/solarr/plugins/metadata.py`.
- [ ] Test validation, codec round-trips, unimplemented adapter fallbacks, capability priority, healthy fallback on failure, and `allowed_kinds` scoping.

### Task 2: Built-in Metadata Providers
- [ ] Implement TMDB `explore_title` (movies + series with `/find` fallback) and `lookup_person` with `w185`/`w342` portrait URLs and adult filtering in `src/solarr/builtins/_tmdb.py` and `tmdb.py`.
- [ ] Implement TheTVDB `explore_title` and `lookup_person` in `src/solarr/builtins/_tvdb.py` and `tvdb.py`.
- [ ] Implement TVmaze `explore_title` and `lookup_person` (including `crewcredits`) in `src/solarr/builtins/_tvmaze.py` and `tvmaze.py`.
- [ ] Implement Audible `explore_title` (crew, `/sims`, series siblings) and `lookup_person` (`404` on 0 results) in `src/solarr/builtins/_audible.py` and `audible.py`.
- [ ] Exclude `src/solarr/builtins/` from the compat-literal scan in `tests/test_architecture.py` and test all four providers in `tests/test_builtin_explore_providers.py`.

### Task 3: Host `RequestBrowser` & Native API Endpoints
- [ ] Add `PERSON_IMAGES_HELD`, `_person_images`, `explore()`, `person()`, and `person_image()` to `src/solarr/requests/browsing.py`.
- [ ] Add response models, payload projections, and the 3 routes in `src/solarr/api/requests/{models,payloads,routes}.py`.
- [ ] Update `tests/test_native_contract.py`, `tests/test_accounts.py`, `tests/test_cli_sync.py`, and add `tests/test_request_exploration_api.py`.
- [ ] Regenerate `src/solarr/openapi.json`, frontend TS client, and Python SDK.

### Task 4: Frontend API, Routing, Horizontal Strips, Title Explore & Person Page
- [ ] Add `requestablePersonImageUrl`, types/mappers in `reads.ts`, queries in `queries.ts`, `fromTitle`/`fromPerson` in `routing/state.ts`, and `external-link` icon in `ui/icon.tsx`.
- [ ] Build `horizontal-strip.tsx`, `person-portrait.tsx`, `title-explore.tsx`, `request-person-page.tsx`, and routes `requests.people.$namespace.$value{.lazy,}.tsx`; update `__root.tsx`, `request-title-page.tsx`, `title-stage.tsx`, `title-details.tsx`, `request-cells.tsx`, and `message-manifest.ts` (extract + compile Lingui).
- [ ] Add unit tests for `HorizontalStrip`, `RequestPersonPage`, enriched `RequestTitlePage`, and update `-requester-access.test.tsx`.

### Task 5: Docs, Changelog & Verification
- [ ] Amend `DESIGN.md`, `docs/adr/0038-host-owned-artwork.md`, `docs/adr/0094-requester-role.md`, `docs/plugins.md`, and add `docs/changelog/requests-title-exploration.md`.
- [ ] Extend `docker/web-verify/specs/requester-fixture.mjs` and `docker/web-verify/specs/requester.mjs`.
- [ ] Run ruff, ty, contract checks, frontend check/test/build/artifact checks, pytest, and real-browser `tools/ui_verify.py` with screenshot inspection.
