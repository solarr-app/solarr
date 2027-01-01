# Slice 1 — Library Media-Kind Tabs, Audiobook Framing & Quality Grouping Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split the Admin Library into per-media-kind underline tabs (`Movies | TV | Audiobooks`) with media-native artwork framing (`1:1` covers for audiobooks), Author · Narrator · Duration facts, per-kind Library view preferences, and domain-grouped Quality Profiles / Custom Formats (`Video | Audio | Shared`).

**Architecture:** Extend `MediaTypeDescriptor` (`cover_aspect`, default Library facts) and `LibraryFactsModule` (`TargetFacts` with `author`, `narrator`, `runtime_minutes`) so core stays 100% media-type-agnostic, persist the new summary columns in `library_summaries` (migration `0072`), expose `cover_aspect` on requester-safe payloads without leaking `/api/v1/media-kinds`, add optional `library.views_by_kind` to `PATCH /api/v1/session/preferences` (keeping `version: 1` per ADR-0062), and upgrade Library + Quality settings UIs with focused Vitest and browser verification.

**Tech Stack:** Python 3.12+ (FastAPI, SQLAlchemy, Alembic, Pydantic, pytest, `ty`, `ruff`), React 19 + TypeScript (TanStack Router, TanStack Query, React Aria, Tailwind CSS v4, Vitest), OpenAPI codegen (`tools/generate_python_sdk.py` + frontend generated client).

**Spec:** `docs/superpowers/specs/2027-01-01-frontend-backend-surfaces-and-media-tabs-design.md` (Slice 1)

## Global Constraints

- Dependency direction: app → parser, never parser → app.
- No `if is_tv:` / `if is_audiobook:` conditionals in core engine code (`src/solarr/library/`, `src/solarr/storage/`, etc.) — all media-type differences live behind `MediaTypeDescriptor` / media-type modules.
- Any `/api/v1` contract change regenerates OpenAPI, frontend TypeScript client, and `packages/sdk-python` (`uv run python tools/generate_python_sdk.py`), and keeps `solarr-cli` in step (`docs/development.md`).
- Requester privacy boundary (ADR-0094): Requester-accessible models stay library-free; the Frontend shell never calls `LibraryRead`-protected `/api/v1/media-kinds` for Requesters.
- Optional media kinds (ADR-0093): When Audiobooks is switched off, no Audiobook tab, `1:1` cover presentation, or Audio quality group is visible; editing a shared Custom Format preserves disabled scopes untouched.
- Design system & WCAG 2.2 AA (`DESIGN.md`): Never stack underline tabs above underline tabs (use grouped panels in Settings); preserve semantic tokens and responsive layout at `320x568`, `390x844`, `768x1024`, `1024x768`, and `1440x900`.
- Strict `ty` typing from the first line — no untyped Python or TypeScript code.

## Review Focus

- **Legacy global `library.views.poster.facts: ["network"]` vs explicit `[]` on Audiobooks tab:** A non-empty legacy list whose fields are all inapplicable to Audiobooks must fall back to Audiobooks' built-in defaults (`Author · Narrator · Duration`), whereas an intentional legacy `[]` must remain empty. *(Pinned in Task 5.)*
- **Stale bulk selection across media-kind tab switches and browser Back/Forward:** Selecting movies then switching to Audiobooks (or navigating Back across tabs) must clear `selected` so bulk edits never mix incompatible quality domains. *(Pinned in Task 5.)*
- **Unqualified `?query=dune` or disabled `?kind=audiobook` URL on `/library`:** Must resolve to a single enabled kind tab (preserving `query`) without falling back to a mixed `All` view or crashing when Audiobooks is off. *(Pinned in Task 5.)*
- **Historical Audiobook request row viewed by a Requester without `/api/v1/media-kinds` access:** Must still receive `cover_aspect: "square"` from the requester-safe payload even if the user's Audiobook allowance was later revoked, with zero calls to `/api/v1/media-kinds`. *(Pinned in Tasks 1 & 4.)*
- **Cross-domain Custom Format edited while Audiobooks is off or on:** Must render in a `Shared formats` panel when both Video and Audio are enabled, and editing it while Audiobooks is off must preserve its disabled `"audiobook"` scope member per ADR-0093. *(Pinned in Task 6.)*

---

## File Map

**Backend:**
- `src/solarr/library/media_types.py` — add `CoverAspect = Literal["poster", "square"]`, `cover_aspect` and `default_library_views` fields on `MediaTypeDescriptor`.
- `src/solarr/api/services.py` — configure `cover_aspect="square"` and audiobook default library facts on the audiobook `MediaTypeDescriptor`.
- `src/solarr/media/presentation.py` — add `author`, `narrator`, `runtime_minutes` to `TargetFacts`.
- `src/solarr/media/audiobook.py`, `src/solarr/media/movie.py`, `src/solarr/media/tv.py` — populate `author`, `narrator`, `runtime_minutes` in `library_facts`.
- `src/solarr/storage/schema.py`, `src/solarr/storage/migrations/versions/0072_library_summary_media_facts.py`, `src/solarr/storage/library_summaries.py` — persist and SQL-sort `author`, `narrator`, `runtime_minutes` in `library_summaries`.
- `src/solarr/library/_readmodel_types.py`, `src/solarr/library/readmodel.py` — add `author`, `narrator`, `runtime_minutes` to `LibraryEntry`; add `author`, `narrator`, `runtime` + `media_kinds` applicability to `LIBRARY_FIELDS`.
- `src/solarr/api/library/models.py`, `src/solarr/api/library/payloads.py`, `src/solarr/api/library/routes.py` — expose `cover_aspect`, `default_library_views` on `MediaKindResponse`; `author`, `narrator`, `runtime_minutes` on `LibraryRowResponse`; `media_kinds` on `LibraryFieldResponse`.
- `src/solarr/api/requests/models.py`, `src/solarr/api/requests/payloads.py`, `src/solarr/api/requests/routes.py` — expose `cover_aspect` on requester-safe models (`RemainingRequestsResponse`, `RequestCandidateResponse`, `RequestableTitleResponse`, `OwnRequestResponse`).
- `src/solarr/accounts/preferences.py`, `src/solarr/api/accounts/models.py`, `src/solarr/api/accounts/payloads.py`, `src/solarr/api/accounts/routes.py` — add `"author"`, `"narrator"`, `"runtime"` to `LibraryFieldId` and optional `library.views_by_kind` to `InterfacePreferences` + `PATCH /api/v1/session/preferences`.

**Generated contracts:**
- `src/solarr/openapi.json`, `frontend/src/api/generated/*`, `packages/sdk-python/*`

**Frontend:**
- `frontend/src/ui/poster.tsx` — add `aspect?: 'poster' | 'square'`.
- `frontend/src/api/reads.ts`, `frontend/src/api/queries.ts`, `frontend/src/api/preferences.ts` — map `coverAspect`, `defaultLibraryViews`, `author`, `narrator`, `runtimeMinutes`, `mediaKinds`, and `libraryViewsByKind`.
- `frontend/src/routing/remembered.ts`, `frontend/src/routes/library.index.lazy.tsx` — single-kind Library resolution preserving `?query=` and clearing incompatible filters on kind switch.
- `frontend/src/features/library-fields.ts`, `frontend/src/features/library-field-values.tsx`, `frontend/src/features/library-options.tsx`, `frontend/src/features/library-page.tsx` — underline media-kind tabs, `1:1` covers, audiobook facts + duration formatting, per-kind Options with legacy fallback rules, bulk-selection clearing, kind-specific empty state.
- `frontend/src/features/target-page.tsx`, `frontend/src/features/requests/discovery-card.tsx`, `frontend/src/features/requests/request-list.tsx`, `frontend/src/features/requests/quick-inspect.tsx`, `frontend/src/features/requests/title-stage.tsx` — pass `aspect={coverAspect}` to `Poster`.
- `frontend/src/features/profiles-page.tsx`, `frontend/src/features/formats-page.tsx` — grouped domain panels (`Video` / `Audio` / `Shared`).
- `frontend/src/i18n/en.ts` (and catalog types) — new labels for Author, Narrator, Duration, empty-tab states, and domain panel headings.

---

### Task 1: Media-Type `cover_aspect` & Requester-Safe Projections

**Files:**
- Modify: `src/solarr/library/media_types.py:81-125`
- Modify: `src/solarr/api/services.py:328-425`
- Modify: `src/solarr/api/library/models.py` (`MediaKindResponse`)
- Modify: `src/solarr/api/library/routes.py:300-315` (`media_kind_payload`)
- Modify: `src/solarr/api/requests/models.py:16-180`
- Modify: `src/solarr/api/requests/payloads.py:60-260`
- Modify: `src/solarr/api/requests/routes.py` (`read_remaining_requests`, `discover_requestable`, `search_requestable`, `read_requestable_title`, `read_requestable_title_explore`, `read_requestable_person`)
- Test: `tests/test_media_registry.py`, `tests/test_request_routes.py`

**Interfaces:**
- Produces:
  - `CoverAspect = Literal["poster", "square"]` on `MediaTypeDescriptor.cover_aspect` (default `"poster"`, `"square"` for audiobook).
  - `MediaTypeRegistry.cover_aspect_for_kind(kind: str) -> CoverAspect` (returns `"poster"` if `kind` is unknown, never raises on historical kinds).
  - `cover_aspect: CoverAspect` field on `MediaKindResponse`, `RemainingRequestsResponse`, `RequestCandidateResponse`, `RequestableTitleResponse`, and `OwnRequestResponse` (inherited by `ListedRequestResponse`).

- [ ] **Step 1: Write failing tests for `cover_aspect` on registry, media-kinds, and requester-safe routes**

In `tests/test_media_registry.py`:
```python
def test_cover_aspect_defaults_to_poster_and_audiobook_is_square(registry):
    assert registry.cover_aspect_for_kind("movie") == "poster"
    assert registry.cover_aspect_for_kind("series") == "poster"
    assert registry.cover_aspect_for_kind("audiobook") == "square"
    assert registry.cover_aspect_for_kind("unknown_historical") == "poster"
```

In `tests/test_request_routes.py`:
```python
def test_requester_payloads_include_cover_aspect_without_media_kinds_access(request_host):
    # Enable audiobooks, create requester with audiobook allowance, submit request,
    # then revoke audiobook allowance and verify GET /api/v1/requests/mine still
    # returns cover_aspect == "square" on the historical row, and GET /api/v1/media-kinds
    # still returns 403 for the requester.
```
Include assertions checking `cover_aspect == "square"` on `GET /api/v1/requests/remaining`, `GET /api/v1/requests/search`, `GET /api/v1/requests/titles/audiobook/...`, and `GET /api/v1/requests/mine` (even after allowance revocation), and `cover_aspect == "poster"` for movies/series.

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_media_registry.py tests/test_request_routes.py -k "cover_aspect" -v`
Expected: FAIL (`AttributeError` / missing `cover_aspect` key).

- [ ] **Step 3: Implement `CoverAspect` on `MediaTypeDescriptor`, `MediaTypeRegistry`, and API models/payloads**

- Define `CoverAspect = Literal["poster", "square"]` in `src/solarr/library/media_types.py`, add `cover_aspect: CoverAspect = "poster"` to `MediaTypeDescriptor`, and add `cover_aspect_for_kind(self, kind: str) -> CoverAspect` on `MediaTypeRegistry` (matching `descriptor.presentation_kind` or `descriptor.metadata_kind.value`, defaulting to `"poster"` for unknown kinds).
- Set `cover_aspect="square"` on the audiobook `MediaTypeDescriptor` in `src/solarr/api/services.py`.
- Add `cover_aspect: CoverAspect` to `MediaKindResponse` and `media_kind_payload`.
- Add `cover_aspect: CoverAspect = "poster"` to `OwnRequestResponse`, `RequestCandidateResponse`, `RequestableTitleResponse`, and `RemainingRequestsResponse`, populated from `host.media_types.cover_aspect_for_kind(...)` inside `src/solarr/api/requests/payloads.py` and `routes.py` (including nested candidates in `RequestableTitleExploreResponse` and `RequestablePersonResponse`).

- [ ] **Step 4: Run tests and typecheck to verify Task 1 passes**

Run: `uv run pytest tests/test_media_registry.py tests/test_request_routes.py tests/test_requests_discovery_api.py tests/test_request_exploration_api.py -v && uv run ty check`
Expected: PASS, zero `ty` errors.

- [ ] **Step 5: Commit Task 1**

```bash
git add src/solarr/library/media_types.py src/solarr/api/services.py src/solarr/api/library/ src/solarr/api/requests/ tests/test_media_registry.py tests/test_request_routes.py
git commit -m "feat(api): expose cover_aspect on media kinds and requester-safe payloads"
```

---

### Task 2: Media-Type Library Facts (`author`, `narrator`, `runtime_minutes`), Summary Migration `0072`, & Field Catalog Applicability

**Files:**
- Modify: `src/solarr/media/presentation.py:230-265` (`TargetFacts`)
- Modify: `src/solarr/media/audiobook.py:575-595` (`AudiobookModule.library_facts`)
- Modify: `src/solarr/media/movie.py:369-390` (`MovieModule.library_facts`)
- Modify: `src/solarr/media/tv.py:372-395` (`TvModule.library_facts`)
- Modify: `src/solarr/library/media_types.py` (`default_library_views` descriptor field)
- Modify: `src/solarr/api/services.py` (set audiobook default poster/list/table facts)
- Create: `src/solarr/storage/migrations/versions/0072_library_summary_media_facts.py`
- Modify: `src/solarr/storage/schema.py:1396-1445` (`LibrarySummaryRow`)
- Modify: `src/solarr/storage/library_summaries.py` (`LibrarySummaryRecord`, `_NULLABLE_SORTS`, `_summary_values`, SQL sort mapping, row hydration)
- Modify: `src/solarr/library/_readmodel_types.py:55-205` (`LibraryEntry`, `LibraryField.media_kinds`, `LIBRARY_FIELDS`)
- Modify: `src/solarr/library/readmodel.py` (populate `author`, `narrator`, `runtime_minutes` in both summary and fallback paths)
- Modify: `src/solarr/api/library/models.py` & `payloads.py` & `routes.py` (`LibraryRowResponse`, `LibraryFieldResponse`, `MediaKindResponse`)
- Test: `tests/test_library_fields.py`, `tests/test_library.py`

**Interfaces:**
- Produces:
  - `TargetFacts(origin="", upcoming=None, latest=None, author="", narrator="", runtime_minutes=None)`
  - `LibraryField(..., media_kinds: tuple[str, ...] | None = None)` where `None` means all kinds, `("audiobook",)` for `"author"` & `"narrator"`, `("movie", "series")` for `"network"` & `"aired"`, `None` for `"runtime"` (`format="duration"`).
  - `LibraryRowResponse` gains `author: str | None`, `narrator: str | None`, `runtime_minutes: int | None`.
  - `LibraryFieldResponse` gains `media_kinds: list[str] | None`.
  - `MediaKindResponse` gains `default_library_views: DefaultLibraryViewsResponse` (`table_columns`, `list_facts`, `poster_facts`), where Movies & TV keep existing defaults (minus `"kind"`) and Audiobooks declares `poster_facts=["author", "narrator", "runtime"]`, `list_facts=["author", "narrator", "runtime", "files", "missing"]`, `table_columns=["author", "narrator", "runtime", "year", "files", "monitored"]`.

- [ ] **Step 1: Write failing tests for audiobook library facts, SQL & fallback sorting, and field applicability**

In `tests/test_library_fields.py`:
```python
def test_library_fields_catalog_includes_author_narrator_runtime_and_media_kinds(client):
    fields = {row["id"]: row for row in client.get("/api/v1/library/fields").json()}
    assert fields["author"]["media_kinds"] == ["audiobook"]
    assert fields["author"]["sortable"] is True
    assert fields["narrator"]["media_kinds"] == ["audiobook"]
    assert fields["runtime"]["format"] == "duration"
    assert fields["runtime"]["sortable"] is True
    assert fields["network"]["media_kinds"] == ["movie", "series"]
    assert fields["aired"]["media_kinds"] == ["movie", "series"]
    assert fields["title"]["media_kinds"] is None

def test_library_rows_expose_and_sort_by_author_narrator_and_runtime_with_nulls_last(client):
    # Add two audiobooks (with distinct author/narrator/runtime_minutes) and one without narrator/runtime.
    # Query GET /api/v1/library?kind=audiobook&sort=author&descending=false
    # Query GET /api/v1/library?kind=audiobook&sort=narrator&descending=false
    # Query GET /api/v1/library?kind=audiobook&sort=runtime&descending=true
    # Verify both SQL summary path and cutoff_unmet fallback path return identical order with nulls last.
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_library_fields.py -k "author_narrator_runtime" -v`
Expected: FAIL (`KeyError: 'author'` / `422` unknown sort).

- [ ] **Step 3: Implement `TargetFacts`, media modules, migration `0072`, `LibrarySummaryStore`, readmodel, and API payloads**

- Extend `TargetFacts` in `src/solarr/media/presentation.py` with `author: str = ""`, `narrator: str = ""`, `runtime_minutes: int | None = None`.
- In `AudiobookModule.library_facts`: set `author=record.author`, `narrator=record.narrator`, `runtime_minutes=default_edition(record).runtime_minutes or (None if metadata is None else metadata.runtime_minutes)`.
- In `MovieModule.library_facts` and `TvModule.library_facts`: set `runtime_minutes=None if metadata is None else metadata.runtime_minutes`.
- Create Alembic migration `0072_library_summary_media_facts.py` (revising `0071_external_user_auth`): add nullable columns `author` (Text, default `""`), `author_sort` (Text, nullable), `narrator` (Text, default `""`), `narrator_sort` (Text, nullable), `runtime_minutes` (Integer, nullable) to `library_summaries`, and delete rows from `library_summary_state` so materialized summaries rebuild cleanly on next read.
- Update `LibrarySummaryRow`, `LibrarySummaryRecord`, `_NULLABLE_SORTS`, `_summary_values`, and SQL sort column mapping in `src/solarr/storage/library_summaries.py`.
- Update `LibraryEntry`, `LibraryField` (`media_kinds: tuple[str, ...] | None = None`), and `LIBRARY_FIELDS` (`author`, `narrator`, `runtime`) in `src/solarr/library/_readmodel_types.py` and `readmodel.py`.
- Add `DefaultLibraryViews` dataclass on `MediaTypeDescriptor` (`src/solarr/library/media_types.py`), configure defaults on movie/tv/audiobook descriptors in `src/solarr/api/services.py`, and expose `author`, `narrator`, `runtime_minutes` on `LibraryRowResponse`, `media_kinds` on `LibraryFieldResponse`, and `default_library_views` on `MediaKindResponse`.

- [ ] **Step 4: Run backend tests, migration test, and `ty check`**

Run: `uv run pytest tests/test_library_fields.py tests/test_library.py tests/test_media_kind_switch.py -v && uv run ty check`
Expected: PASS, zero `ty` errors.

- [ ] **Step 5: Commit Task 2**

```bash
git add src/solarr/media/ src/solarr/library/ src/solarr/storage/ src/solarr/api/ tests/test_library_fields.py
git commit -m "feat(library): add media-type author, narrator, runtime facts and field applicability"
```

---

### Task 3: Per-Kind Library View Preferences (`views_by_kind`) & Contract Regeneration

**Files:**
- Modify: `src/solarr/accounts/preferences.py:94-135, 315-563`
- Modify: `src/solarr/api/accounts/models.py` (`LibraryViewsByKind`, `LibraryPreferencesModel`)
- Modify: `src/solarr/api/accounts/payloads.py` & `routes.py` (`PATCH /api/v1/session/preferences`)
- Regenerate: `src/solarr/openapi.json`, `frontend/src/api/generated/*`, `packages/sdk-python/*`
- Test: `tests/test_interface_preferences.py`, CLI/OpenAPI contract tests

**Interfaces:**
- Consumes: `LibraryFieldId` values `"author"`, `"narrator"`, `"runtime"` from Task 2.
- Produces:
  - `InterfacePreferences.library_views_by_kind: Mapping[HostWord, LibraryViewOptions]` serialized at `library.views_by_kind` in `GET /api/v1/session/preferences` and `SessionResponse.preferences` (optional key, keeping `version: 1` per ADR-0062).
  - `PATCH /api/v1/session/preferences` accepts merge patches to `library.views_by_kind.<kind>.<layout>` (`table.columns`, `list.facts`, `poster.facts`, `poster.size`), where `null` resets that key, `[]` persists explicit empty list, invalid kind keys or unknown field IDs return `422`.

- [ ] **Step 1: Write failing tests for `library.views_by_kind` merge-patch, reset, and validation**

In `tests/test_interface_preferences.py`:
```python
def test_library_views_by_kind_patches_independently_and_resets_with_null(client):
    # PATCH {"library": {"views_by_kind": {"audiobook": {"poster": {"facts": ["author", "runtime"]}}}}}
    # PATCH {"library": {"views_by_kind": {"movie": {"poster": {"facts": []}}}}}
    # Assert both audiobook and movie entries persist side by side without overwriting each other.
    # PATCH {"library": {"views_by_kind": {"audiobook": {"poster": {"facts": None}}}}}
    # Assert audiobook poster facts resets to None while movie poster facts remains [].

def test_library_views_by_kind_accepts_new_fields_and_rejects_invalid_kind_or_field(client):
    # Assert "author", "narrator", "runtime" are accepted in both views and views_by_kind.
    # Assert invalid kind key "BAD KIND" or unknown field "bogus" returns 422.
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_interface_preferences.py -k "views_by_kind" -v`
Expected: FAIL (`422` extra_forbidden on `views_by_kind`).

- [ ] **Step 3: Implement `library.views_by_kind` and regenerate OpenAPI, TS client, and Python SDK**

- Add `"author"`, `"narrator"`, `"runtime"` to `LibraryFieldId` in `src/solarr/accounts/preferences.py`.
- Add `library_views_by_kind: Mapping[HostWord, LibraryViewOptions] = dataclass_field(default_factory=dict)` to `InterfacePreferences`, serialize under `"library": { ..., "views_by_kind": ... }`, and parse tolerantly on read (dropping unknown field IDs; preserving explicit `[]`; validating `HOST_WORD_PATTERN` and `MAX_ADD_KINDS` limit on write).
- Update Pydantic models in `src/solarr/api/accounts/models.py`, `payloads.py`, and `routes.py` so `PATCH /api/v1/session/preferences` validates and merges `library.views_by_kind`.
- Regenerate OpenAPI, frontend TypeScript client, and Python SDK:
  - Run `uv run python tools/generate_python_sdk.py` (and the repo's OpenAPI + frontend API codegen commands; check `package.json` / `tools/` for exact scripts).

- [ ] **Step 4: Run backend preference, OpenAPI, and CLI contract tests**

Run: `uv run pytest tests/test_interface_preferences.py tests/test_accounts.py -v && uv run ty check`
Expected: PASS, zero `ty` errors, clean generated SDK/client diff.

- [ ] **Step 5: Commit Task 3**

```bash
git add src/solarr/accounts/preferences.py src/solarr/api/accounts/ src/solarr/openapi.json frontend/src/api/generated/ packages/sdk-python/ tests/test_interface_preferences.py
git commit -m "feat(preferences): add per-kind library view options and regenerate API clients"
```

---

### Task 4: `Poster` `aspect="square"` Support Across Frontend & Library

**Files:**
- Modify: `frontend/src/ui/poster.tsx`
- Modify: `frontend/src/api/reads.ts` (`MediaKindRow`, `LibraryRow`, `RequestCandidate`, `RequestableTitle`, `OwnRequest`, `RemainingRequests`)
- Modify: `frontend/src/api/queries.ts` (map `coverAspect`, `defaultLibraryViews`, `author`, `narrator`, `runtimeMinutes`, `mediaKinds`, `libraryViewsByKind`)
- Modify: `frontend/src/api/preferences.ts` (merge patch support for `libraryViewsByKind`)
- Modify: `frontend/src/features/requests/discovery-card.tsx`
- Modify: `frontend/src/features/requests/request-list.tsx`
- Modify: `frontend/src/features/requests/quick-inspect.tsx`
- Modify: `frontend/src/features/requests/title-stage.tsx`
- Modify: `frontend/src/features/target-page.tsx`
- Test: `frontend/src/ui/poster.test.tsx`, `frontend/src/features/requests/quick-inspect.test.tsx`

**Interfaces:**
- Consumes: Generated TS types from Task 3 (`cover_aspect`, `default_library_views`, `author`, `narrator`, `runtime_minutes`, `media_kinds`, `views_by_kind`).
- Produces:
  - `CoverAspect = 'poster' | 'square'` in `frontend/src/ui/poster.tsx` and `frontend/src/api/reads.ts`.
  - `PosterProps.aspect?: CoverAspect` (`'poster'` → `aspect-[2/3]`, `'square'` → `aspect-square`).
  - `PreferencesChange.libraryViewsByKind?: Readonly<Record<string, LibraryViewsOptions>>` in `frontend/src/api/preferences.ts`.

- [ ] **Step 1: Write failing tests for square `Poster` aspect and requester card/list square rendering**

In `frontend/src/ui/poster.test.tsx`:
```tsx
test('renders square 1:1 box when aspect="square" and 2:3 by default', () => {
  const { rerender } = render(<Poster alt="Dune" src="/poster" />)
  expect(screen.getByRole('img').parentElement?.className).toContain('aspect-[2/3]')
  rerender(<Poster alt="Project Hail Mary" aspect="square" src="/poster" />)
  expect(screen.getByRole('img').parentElement?.className).toContain('aspect-square')
})
```
In `frontend/src/features/requests/quick-inspect.test.tsx` / `my-requests-page.test.tsx`: assert an audiobook candidate or historical request row with `cover_aspect: 'square'` renders with `aspect-square` without requesting `/api/v1/media-kinds`.

- [ ] **Step 2: Run Vitest to verify tests fail**

Run: `npm --prefix frontend test -- src/ui/poster.test.tsx`
Expected: FAIL (`aspect` prop not supported / `aspect-[2/3]` rendered).

- [ ] **Step 3: Implement `Poster` `aspect`, frontend API mappers, and square artwork threading**

- Add `aspect?: 'poster' | 'square'` to `Poster` in `frontend/src/ui/poster.tsx` (`aspect === 'square' ? 'aspect-square' : 'aspect-[2/3]'`).
- Update `frontend/src/api/reads.ts`, `queries.ts`, and `preferences.ts` to map `coverAspect`, `defaultLibraryViews`, `author`, `narrator`, `runtimeMinutes`, `mediaKinds`, and `libraryViewsByKind` (applying per-kind merge updates in `applyChange` and `updateOwnPreferences`).
- Pass `aspect={candidate.coverAspect}` / `row.coverAspect` / `title.coverAspect` in `DiscoveryCard`, `RequestList`, `QuickInspect`, `TitleStage`, and `TargetPage` (via the target's media kind from `mediaKindsQuery`).

- [ ] **Step 4: Run Vitest and TypeScript typecheck**

Run: `npm --prefix frontend test -- src/ui/poster.test.tsx src/features/requests/quick-inspect.test.tsx src/features/requests/my-requests-page.test.tsx && npm --prefix frontend run typecheck`
Expected: PASS, zero TS errors.

- [ ] **Step 5: Commit Task 4**

```bash
git add frontend/src/ui/poster.tsx frontend/src/ui/poster.test.tsx frontend/src/api/ frontend/src/features/requests/ frontend/src/features/target-page.tsx
git commit -m "feat(ui): support square cover artwork across requester and library surfaces"
```

---

### Task 5: Single-Kind Library Underline Tabs, Audiobook Facts & Per-Kind `LibraryOptions`

**Files:**
- Modify: `frontend/src/routing/remembered.ts` (`resolveLibrary`, `rememberLibrary`)
- Modify: `frontend/src/routes/library.index.lazy.tsx`
- Modify: `frontend/src/features/library-fields.ts` (`author`, `narrator`, `runtime`, `fieldsForKind`)
- Modify: `frontend/src/features/library-field-values.tsx` (render `author`, `narrator`, formatted `runtime` duration)
- Modify: `frontend/src/features/library-options.tsx` (per-kind `resolveViews`, ADR-0062 legacy fallback rule, kind-scoped `LibraryOptions` saving to `libraryViewsByKind[kind]`)
- Modify: `frontend/src/features/library-page.tsx` (underline `KindTabs` bar, `aspect={coverAspect}`, clear `selected` on kind change, remove `KindFilter`, hide `kind` column/fact, kind-specific empty state, TV-only `numberingSuggested`)
- Modify: `frontend/src/i18n/en.ts` (labels for Author, Narrator, Duration, empty-tab message)
- Test: `frontend/src/features/library-page.test.tsx`, `frontend/src/routing/remembered.test.ts`

**Interfaces:**
- Consumes: `Poster` `aspect`, `MediaKindRow.coverAspect` / `defaultLibraryViews`, `LibraryRow.author` / `narrator` / `runtimeMinutes`, `LibraryField.mediaKinds`, `InterfacePreferences.libraryViewsByKind` from Task 4.
- Produces:
  - `resolveViewsForKind(catalog, kind, defaultViews, savedByKind, legacySaved, hidden) -> ResolvedViews` implementing the exact fallback rule (per-kind saved → legacy filtered, where non-empty legacy filtering to `0` fields falls back to `defaultViews`, while explicit `[]` stays `[]`).
  - Single-kind `LibraryPage` with underline media-kind tabs (`Movies | TV | Audiobooks`).

- [ ] **Step 1: Write failing tests covering tabs, audiobook defaults, legacy fallback, selection hygiene, and empty states**

In `frontend/src/features/library-page.test.tsx`:
- `renders underline media-kind tabs in host order and omits KindFilter dropdown` (Movies, TV, Audiobooks when enabled; omits tab bar if only 1 kind enabled).
- `resolves unqualified ?query=dune and disabled ?kind=audiobook bookmarks to a single enabled kind while preserving query`.
- `clears bulk selection when switching media-kind tabs or navigating back to another tab`.
- `renders audiobooks with 1:1 square covers and Author · Narrator · Duration facts by default`.
- `falls back to audiobook defaults when legacy global poster.facts=["network"] filters to zero applicable fields, but preserves explicit legacy []`.
- `saves LibraryOptions changes under library.views_by_kind[kind] without clobbering other kinds and hides inapplicable fields`.
- `shows numberingSuggested chip only on series tab and shows kind-specific empty state when another kind has titles`.

- [ ] **Step 2: Run Vitest to verify tests fail**

Run: `npm --prefix frontend test -- src/features/library-page.test.tsx`
Expected: FAIL on new assertions.

- [ ] **Step 3: Implement single-kind Library tabs, audiobook facts, and per-kind `LibraryOptions`**

- Update `resolveLibrary` (`frontend/src/routing/remembered.ts`) to resolve `kind` cleanly from `link.kind` (ignoring `'all'` and disabled kinds) → `views.kind` → first enabled presentation kind, **even when `link.query` is set** (so `/library?query=dune` stays single-kind rather than reverting to `All`).
- Add `'author'`, `'narrator'`, `'runtime'` to `libraryFieldIds`, `fieldLabelKeys`, `fieldSentenceKeys`, and `library-field-values.tsx` (format `runtimeMinutes` cleanly, e.g., `16h 10m` / `45m`, matching `runtimeLabel` in requests).
- Implement `resolveViewsForKind` in `frontend/src/features/library-options.tsx`:
  - Exclude `'kind'` from single-kind choices and resolved columns/facts.
  - Filter catalog choices by `field.mediaKinds === null || field.mediaKinds.includes(activeKind)`.
  - Save edits under `{ libraryViewsByKind: { [activeKind]: ... } }` and reset under `{ libraryViewsByKind: { [activeKind]: { ...: null } } }`.
- Update `LibraryPage`:
  - Render React Aria underline `Tabs` (`Movies | TV | Audiobooks` with icons from `kindIcon`, hidden if `< 2` enabled kinds) above `FilterBar`, matching Discover's visual grammar.
  - Remove `KindFilter` from `FilterBar` and from `activeCount`.
  - Clear `selected` and `anchor.current` whenever `activeKind` changes (via `useEffect` / render-time key comparison on `activeKind`).
  - Pass `aspect={activeMediaKind.coverAspect}` to `Poster` in `PosterCard` and `LibraryItem`.
  - Show `numberingSuggested` chip only when `activeKind === 'series'` (or forced by URL).
  - Show kind-specific empty state when active tab has 0 items but host has titles in another kind (checking an unfiltered count or total hint), keeping `EmptyLibrary` when the entire host is empty.

- [ ] **Step 4: Run Vitest and TypeScript typecheck**

Run: `npm --prefix frontend test -- src/features/library-page.test.tsx src/routing/remembered.test.ts && npm --prefix frontend run typecheck`
Expected: PASS, zero TS errors.

- [ ] **Step 5: Commit Task 5**

```bash
git add frontend/src/routing/remembered.ts frontend/src/routes/library.index.lazy.tsx frontend/src/features/library-fields.ts frontend/src/features/library-field-values.tsx frontend/src/features/library-options.tsx frontend/src/features/library-page.tsx frontend/src/features/library-page.test.tsx frontend/src/i18n/
git commit -m "feat(library): add media-kind underline tabs, audiobook facts, and per-kind view options"
```

---

### Task 6: Domain-Grouped Quality Profiles & Custom Formats (`Video | Audio | Shared`)

**Files:**
- Modify: `frontend/src/features/profiles-page.tsx:55-260`
- Modify: `frontend/src/features/formats-page.tsx:65-260`
- Modify: `frontend/src/i18n/en.ts` (panel headings: `Video profiles`, `Audio profiles`, `Video formats`, `Audio formats`, `Shared formats`)
- Test: `frontend/src/features/formats-page.test.tsx`, `frontend/src/features/profiles-page.test.tsx` (create if absent)

**Interfaces:**
- Consumes: `useShownProfiles`, `useShownFormats`, `mediaKindsQuery` (`qualityDomain`).
- Produces: Domain-grouped Settings panels (no nested underline tabs under `SectionNav`).

- [ ] **Step 1: Write failing tests for domain-grouped Profiles and `Video | Audio | Shared` Custom Formats**

In `frontend/src/features/formats-page.test.tsx`:
- `renders flat list when only one quality domain is enabled (audiobooks off)`.
- `groups custom formats into Video formats, Audio formats, and Shared formats when audiobooks is enabled`.
- `omits Shared formats panel when no format spans both domains`.
- `preserves disabled audiobook scope member when editing a shared format while audiobooks is switched off` (ADR-0093).

In `frontend/src/features/profiles-page.test.tsx`:
- `renders flat profiles panel when only video domain is enabled`.
- `renders separate Video profiles and Audio profiles panels when audiobooks is enabled`.

- [ ] **Step 2: Run Vitest to verify tests fail**

Run: `npm --prefix frontend test -- src/features/formats-page.test.tsx src/features/profiles-page.test.tsx`
Expected: FAIL on grouped panel headings.

- [ ] **Step 3: Implement grouped domain panels in `ProfilesPage` and `FormatsPage`**

- In `ProfilesPage`: when `domains.length > 1`, render one `Panel` per quality domain (`Video profiles`, `Audio profiles`) — each with its domain's profiles and a domain-scoped **Add profile** action (pre-selecting `activeDomain`) — instead of interleaving video and audio cards in one grid. Keep the single flat `Panel` when `domains.length <= 1`.
- In `FormatsPage`: compute enabled domains per format by mapping each enabled `mediaKind` in `format.mediaKinds` to its `qualityDomain`:
  - Matches only video domain → **Video formats**
  - Matches only audio domain → **Audio formats**
  - Matches multiple enabled domains (or `mediaKinds.length === 0` global) → **Shared formats** (render this panel only when non-empty)
  - Keep a single flat `Panel` when only one quality domain is enabled, and keep `offKinds` preservation in `FormatEditor` intact so editing while Audiobooks is off never strips `"audiobook"`.

- [ ] **Step 4: Run Vitest and TypeScript typecheck**

Run: `npm --prefix frontend test -- src/features/formats-page.test.tsx src/features/profiles-page.test.tsx && npm --prefix frontend run typecheck`
Expected: PASS, zero TS errors.

- [ ] **Step 5: Commit Task 6**

```bash
git add frontend/src/features/profiles-page.tsx frontend/src/features/profiles-page.test.tsx frontend/src/features/formats-page.tsx frontend/src/features/formats-page.test.tsx frontend/src/i18n/
git commit -m "feat(settings): group quality profiles and custom formats by media domain"
```

---

### Task 7: Changelog, Full Verification Suite & Focused Browser Check

**Files:**
- Create: `docs/changelog/slice-1-library-media-tabs.md` (following `docs/changelog/README.md`)

- [ ] **Step 1: Add Slice 1 changelog fragment**

Write a concise user-facing changelog entry in `docs/changelog/` following `docs/changelog/README.md`.

- [ ] **Step 2: Run full backend & frontend verification checks**

Run:
```bash
uv run ruff check && uv run ruff format --check && uv run ty check && uv run pytest
npm --prefix frontend run typecheck && npm --prefix frontend test && npm --prefix frontend run build
```
Expected: All pass with zero errors.

- [ ] **Step 3: Run focused browser verification via `tools/ui_verify.py` (per `$solarr-ui-verify`)**

Verify desktop (`1440x900`) and mobile (`390x844`) layouts and inspect screenshots for:
- Library underline tabs (`Movies | TV | Audiobooks`), `1:1` audiobook covers without side-cropping, Author · Narrator · Duration facts, and Options popover (no overflow, clean focus/keyboard nav).
- Settings → Quality Profiles and Custom Formats domain-grouped panels with Audiobooks enabled (no double underline tabs, clean responsive stacking).
- Discover / Requests audiobook `1:1` cover rendering.

- [ ] **Step 4: Commit changelog and any polish fixes**

```bash
git add docs/changelog/
git commit -m "docs(changelog): note Slice 1 library media tabs and quality grouping"
```
