# Requester Role Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A household member with the Requester role searches, requests movies, TV seasons and audiobooks within limits the admin sets, sees which titles are already available, and follows their own requests, without being able to browse the library.

**Architecture:** A separate area. The role holds one permission, `requests.own`, which no existing route accepts; every route it may call lives under `/api/v1/requests` with response models of its own. A request resolves metadata outside any lock, then checks, adds, monitors and records in one write on the host's `WriteCoordinator`. Statuses are computed on read. Core learns about seasons and default editions through one new media protocol.

**Tech Stack:** Python 3.12, FastAPI, SQLite + Alembic, pytest, ty, Ruff; `solarr-sdk-python`, `solarr-cli`; React 19, TanStack Router/Query, TypeScript, Lingui, Vite+.

**Spec:** `docs/superpowers/specs/2026-12-29-requester-role-design.md`. Issue [#106](https://github.com/solarr-app/solarr/issues/106).

**PR split (mandatory):** two sequential PRs from `main`, no release between them.
- **PR 1 (Tasks 1–8, merged as #127):** permissions, storage, service, routes, CLI, ADR.
- **PR 2 (Tasks 9–14):** what is available, pages, the role in Settings → Users, setup guide, changelog. It closes #106.

## Global Constraints

- **Refused unless listed.** A Requester reaches only `/api/v1/requests/*` marked `requests.own`, their session and preferences routes, and the API description. No existing route gains an exception.
- **Of a title the person did not request, only its availability is shown** (amended 2026-12-30; PR 1 was built to hide that too): the marks "Available" and "Partly available" of the spec's "What is already there", in search and on the title page. No owner, key, monitoring, file, path, folder, profile, other person or provider error text reaches a Requester; the reason goes to the log at info level.
- **`requests.own` belongs to the Requester alone** and needs a signed-in account. Admin and API key do not hold it; both hold `requests.view`.
- **No media-type branch in core** (`tests/test_architecture.py`). Core never asks "is this TV?".
- **Name and year never decide identity.** Ids do; when they cannot, the request is refused.
- **One write.** Permission, media type, defaults, limit, find or add, monitoring and rows happen in one `WriteCoordinator.run`; all or nothing. No network call happens inside it.
- **Limits:** rolling seven days, counted per person and media type; each movie, audiobook and season is one. Defaults of a new Requester: Movies on, 5; TV on, 3; Audiobooks off, 5. No stored value for a media type means it may not be requested.
- **Host defaults start unset.** Unset, or pointing at a deleted folder or profile: "Movie requests are not set up yet. Ask your admin."
- **Refusal text:** "This could not be requested. Ask your admin." for every reason, a failing source included. A refusal is neither recorded nor counted.
- Specials are never offered. Only the default edition is requested.
- **Admins, Editors, Viewers and the Sonarr/Radarr APIs do not change.** Existing tests change only where a task names them.
- Migrations are idempotent and qualified on a private copy of the snapshot. Fixtures, PRs and issues hold no instance data.
- `src/solarr/openapi.json`, `solarr-sdk-python`, `solarr-cli`, `frontend/src/api/generated/` and Lingui catalogs are regenerated in the task that changes them.
- **Checks per task:** the named tests, `uv run ty check`, `uv run ruff check`, `uv run ruff format --check .`. **Per PR:** `uv run pytest` in the foreground, `./node_modules/.bin/vp -C frontend run check|test|build`; PR 2 also `tools/ui_verify.py` for its features.

## Review Focus

1. **A requested season has no episodes left after a refresh, or a request's item vanished** → "Not out yet", never "Available" because nothing is missing. `test_a_request_without_items_is_not_available` (Task 6).
2. **Two people request the same season at once** → one title, two rows, each counted, one search, and neither sees the other. `test_two_people_requesting_one_season_share_the_title` (Task 5).
3. **The metadata source is down** → my requests and the calendar still load; only search and title pages say it is unavailable. `test_requests_and_calendar_never_ask_a_source` (Tasks 6, 7).
4. **A download of the title is already running or waiting for import when it is requested** → no second search for those items; the status says Downloading or On hold. `test_items_in_flight_are_not_searched_again` (Task 5).
5. **The admin changes the role or a media type while a request waits for the source** → refused, nothing added or recorded. `test_permission_is_checked_again_inside_the_write` (Task 5).

## Files

| File | Responsibility |
| --- | --- |
| `src/solarr/accounts.py`, `src/solarr/routes/{kernel,accounts,change_feed,library}.py`, `src/solarr/storage/accounts.py` | Role, permissions, sessions, feed check, preferences, `Vary: Cookie` |
| `src/solarr/storage/migrations/versions/0069_requests.py` (new), `src/solarr/storage/{schema,database}.py`, `src/solarr/storage/requests.py` (new) | Tables, `RequestStore`, clearing a removed title's link |
| `src/solarr/request_settings.py` (new) | Root folder and profile per media type |
| `src/solarr/media/requesting.py` (new), `src/solarr/media/{tv,movie,audiobook}.py`, `src/solarr/media_types.py` | `RequestableModule`; new-Requester defaults on the descriptor |
| `src/solarr/request_identity.py` (new), `src/solarr/library_writes.py`, `src/solarr/storage/metadata.py` | Which held title a request means |
| `src/solarr/discovery.py` | `resolve` and `place` as separate steps |
| `src/solarr/title_requests.py` (new) | `RequestService`: rules, limit, the one write, the search |
| `src/solarr/request_status.py` (new) | Statuses and the calendar of requests |
| `src/solarr/request_browsing.py` (new) | Search, title and poster from metadata alone |
| `src/solarr/routes/requests.py` (new), `src/solarr/api.py` | Routes and composition |
| `packages/cli/src/solarr_cli/{parser,server,commands}.py`, `docs/adr/0094-requester-role.md` (new) | CLI, decision record |
| `frontend/src/{shell,routes,api}/*`, `frontend/src/features/requests/*` (new), `frontend/src/features/{users,general}-page.tsx` | Pages, gating, admin side |
| `tools/ui_verify.py`, `docs/{setup,ui-verification}.md`, `docs/changelog/requester-role.md` (new) | Browser checks, operator docs |

Confirm module file names with `ls` where a table entry groups several; do not create a second file for an existing responsibility.

---

## PR 1: host and CLI

### Task 1: The role, and what already open sessions may still see

**Files:**
- Modify: `src/solarr/accounts.py`, `src/solarr/routes/{kernel,accounts,change_feed,library}.py`
- Test: `tests/test_accounts.py`, `tests/test_native_change_feed.py`, `tests/test_artwork.py`

**Interfaces — Produces:**
```python
Permission = Literal[
    "library.read",
    "library.manage",
    "settings.manage",
    "users.manage",
    "requests.own",
    "requests.view",
]
Role = Literal["admin", "editor", "viewer", "requester"]
ADMIN_PERMISSIONS: frozenset[
    Permission
]  # every permission but "requests.own"; replaces ALL_PERMISSIONS
# routes/kernel.py
RequestsOwn  # Access("requests.own", users_only=True)
RequestsView  # Access("requests.view")
```

- [ ] **Step 1: Failing tests**
  - `test_accounts.py::test_requester_holds_only_its_own_requests`: `ROLE_PERMISSIONS["requester"] == {"requests.own"}`; admin and the API key principal equal `ADMIN_PERMISSIONS`; `"requests.own" not in ADMIN_PERMISSIONS`; editor and viewer sets are unchanged.
  - `test_becoming_a_requester_ends_every_session`: an admin with two sessions is made a Requester by another admin → both cookies answer 401; an admin demoting **themselves** (another admin exists) loses the current session too, although `keeping` is passed.
  - `test_another_role_change_keeps_the_own_session`: today's behaviour for admin → editor.
  - `test_a_requester_preferences_answer_omits_add_choices`: saved folder and profile choices are absent from `GET` and from the `PATCH` answer, and are back after the role returns to editor.
  - `test_native_change_feed.py::test_open_stream_sends_nothing_after_the_session_ends`: open a stream as admin, make the account a Requester, publish a change at once → the stream ends without an event. The same for a role change that keeps `library.read` → the event arrives.
  - `test_artwork.py::test_library_posters_vary_by_cookie`: `Vary: Cookie` on the 200 and the 304.
- [ ] **Step 2: RED** — `uv run pytest tests/test_accounts.py tests/test_native_change_feed.py tests/test_artwork.py -n0`.
- [ ] **Step 3: Implement.** The feed checks after `subscription.next(...)` returns and before the first `yield`, for every non-empty batch and at least every `CHANGE_FEED_IDLE_SECONDS`; the check is "a principal exists **and** holds `library.read`". `AccountService.update` ignores `keeping` when the new role is `requester` and the old one is not. `Vary` is set in `image_response`. Replace every use of `ALL_PERMISSIONS`. Regenerate the clients; add the message keys the frontend's exhaustive role record needs so that its checks pass, without offering the role in Settings → Users yet.
- [ ] **Step 4: GREEN**, then commit `feat(accounts): add the requester role`.

---

### Task 2: Store requests and what each person may ask for

**Files:**
- Create: `src/solarr/storage/migrations/versions/0069_requests.py`, `src/solarr/storage/requests.py`, `tests/test_request_store.py`
- Modify: `src/solarr/storage/{schema,database,accounts}.py`, `src/solarr/accounts.py`, `src/solarr/routes/accounts.py`, `src/solarr/media_types.py`, `src/solarr/api.py`, `tests/test_accounts.py`

**Interfaces — Produces:**
```python
@dataclass(frozen=True, slots=True)
class TitleRequest:
    id: int
    user_id: int
    target: LibraryTarget | None                  # None once the title was removed
    kind: str                                     # MetadataKind value
    identifiers: tuple[MetadataIdentifier, ...]   # the requested one first
    title: str
    year: int | None
    part: str | None                              # an ItemGroup key
    part_label: str | None
    requested_at: datetime                        # UTC

@dataclass(frozen=True, slots=True)
class RequestAllowance:
    kind: str
    allowed: bool
    weekly_limit: int | None                      # None: no limit

class RequestStore:
    def record(self, requests: Sequence[NewRequest]) -> tuple[TitleRequest, ...]
    def of_user(self, user_id: int) -> tuple[TitleRequest, ...]            # newest first
    def everyone(self) -> tuple[tuple[TitleRequest, str], ...]             # with username, newest first
    def counted_since(self, user_id: int, kind: str, since: datetime) -> int
    def any(self) -> bool
    def allowances(self, user_id: int) -> tuple[RequestAllowance, ...]
    def set_allowances(self, user_id: int, allowances: Sequence[RequestAllowance]) -> None
```
`NewRequest` is `TitleRequest` without `id`. `MediaTypeDescriptor` gains `request_default: RequestAllowance` (movie 5 on, series 3 on, audiobook 5 off). `UserBody` and `UserUpdateBody` gain `requests: list[RequestAllowanceBody] | None = None`; `UserResponse` gains `requests: list[RequestAllowanceResponse] | None`, null unless the role is `requester`, listing enabled media types only.

**Schema:** `requests(id, user_id FK users ON DELETE CASCADE, owner NULL, target_key NULL, kind, identifiers JSON, title, year NULL, part NOT NULL DEFAULT '', part_label NULL, requested_at)`; a unique index on `(user_id, owner, target_key, part)` where `target_key IS NOT NULL`; an index on `(user_id, kind, requested_at)`. `request_allowances(user_id FK CASCADE, kind, allowed, weekly_limit NULL, PRIMARY KEY (user_id, kind))`. `owner`/`target_key` are plain columns: a metadata refresh deletes and reinserts `library_targets` rows.

- [ ] **Step 1: Failing tests**
  - `test_request_survives_a_metadata_refresh`: record, run the real refresh path that replaces the title's row, `target` unchanged.
  - `test_removing_the_title_unlinks_its_requests_for_good`: after `TargetRemovalService` removes it, `target is None`; adding the same title again leaves it `None`; a rolled-back removal leaves it linked.
  - `test_removing_the_account_removes_its_requests`.
  - `test_one_row_per_person_title_and_part`: a second identical row raises; the same after the title was removed is stored.
  - `test_a_new_requester_gets_the_defaults`: created without `requests` → movie `(True, 5)`, series `(True, 3)`, audiobook `(False, 5)` when audiobooks are on; not listed when off, and then not allowed once switched on.
  - `test_allowances_change_with_the_role_or_not_at_all`: a refused update (last admin) stores no allowances; an unknown media type or a limit below 1 answers 422; `null` limit is no limit; changing to viewer and back keeps them.
  - `test_migration_0069_runs_twice` following the `0068` test.
- [ ] **Step 2: RED**, **Step 3: Implement** (allowances are written in the same transaction as the account; clearing goes into `_drop_target_facts`), **Step 4: GREEN**.
- [ ] **Step 5:** Commit `feat(requests): store requests and allowances`.

---

### Task 3: Defaults for requested titles, and what a media type offers

**Files:**
- Create: `src/solarr/request_settings.py`, `src/solarr/media/requesting.py`, `tests/test_request_settings.py`, `tests/test_requestable_modules.py`
- Modify: `src/solarr/media/{tv,movie,audiobook,__init__}.py`

**Interfaces — Produces:**
```python
@dataclass(frozen=True, slots=True)
class RequestDefaults:
    root_folder_key: str
    profile_key: str

class RequestDefaultSettings:
    def get(self, kind: str) -> RequestDefaults | None      # None when unset, or when either is gone
    def stored(self) -> Mapping[str, tuple[str | None, str | None]]
    def set(self, kind: str, *, root_folder_key: str | None, profile_key: str | None) -> None

@runtime_checkable
class RequestableModule(Protocol):
    def request_parts(self, metadata: MetadataResult) -> tuple[ItemGroup, ...] | None
        # What can be requested, from metadata alone. None: the type divides nothing.
    def requested_items(self, target: LibraryTarget, part: str | None) -> tuple[str, ...]
        # Item keys of the part, or of the default edition; () when there is none.
    def request_refusal(
        self, target: LibraryTarget, metadata: MetadataResult, parts: Collection[str]
    ) -> str | None
        # Why these cannot be requested of a held title, in words for the log.
```

- [ ] **Step 1: Failing tests**
  - `test_defaults_are_unset_until_both_exist`: none; only a folder → `None`; both → value; deleting the folder, or the profile → `None`; a profile of another quality domain is refused with `ValueError`.
  - `test_tv_offers_seasons_with_episodes_and_no_specials`: metadata with seasons 0, 1, 2 and an announced season without episodes → keys `season-1`, `season-2`, equal to the `ItemGroup.key` that `present` gives the stored episodes.
  - `test_a_series_with_only_specials_offers_nothing`: `()`, not `None`.
  - `test_movies_and_audiobooks_divide_nothing`: `None`.
  - `test_the_default_edition_is_what_is_requested`: a movie and a book with two editions → the default's item key only; without a default edition → `()` and a refusal.
  - `test_ids_of_another_edition_are_refused`: Audible id of the second recording → refusal; of the default → `None`.
  - `test_other_numbering_or_unlisted_season_is_refused`: a series for which `listing_refusal` answers; a season the stored catalog lacks.
- [ ] **Step 2: RED**, **Step 3: Implement** (TV reuses the group builder behind `present`, and `listing_refusal`), **Step 4: GREEN**, commit `feat(requests): let media types say what can be requested`.

---

### Task 4: Find the right title, and add without waiting inside a write

**Files:**
- Create: `src/solarr/request_identity.py`, `tests/test_request_identity.py`
- Modify: `src/solarr/{discovery,library_writes,api}.py`, `src/solarr/storage/metadata.py`, `tests/test_discovery.py`, `tests/test_library_writes.py`

**Interfaces — Produces:**
```python
class CannotTell(ValueError): ...    # its text is for the log only

class HeldTitleFinder:
    def find(self, owner: str, metadata: MetadataResult) -> LibraryTarget | None   # raises CannotTell

# discovery.py
@dataclass(frozen=True, slots=True)
class ResolvedTitle:
    kind: str
    owner: str
    provider_key: str
    metadata: MetadataResult
    add: MetadataAdd                 # everything it needs from the network is already bound

class FolderTaken(ValueError): ...

class DiscoveryService:
    def resolve(self, kind: str, identifier: MetadataIdentifier) -> ResolvedTitle        # network, no write
    def place(self, title: ResolvedTitle, *, root_folder_key: str, profile_key: str,
              monitored: bool = True, item_monitoring: bool | Mapping[str, bool] = True,
              path: str | None = None, only_free_folder: bool = False) -> AddedTarget     # no network
```
`KindBinding` gains `prepare: Callable[[MetadataResult], MetadataAdd] | None = None`: called by `resolve`, it returns the add with prefetched facts. The series binding supplies one that calls `fetch_mappings` and binds the result; `add_series` gains `scene_mappings: tuple[XemMapping, ...] | None | Unset` and fetches only when unset. `add` becomes `resolve` + `place` where nothing else changes for its callers.

**Rules of `find`:** collect every title one of the metadata's ids names, by column, by target key, by any edition's Audible id, and by the ids in stored metadata. One → it. Several → `CannotTell`. None → look for a held title of the same normalized name and year: when it shares an id namespace with the request, the ids differ and it is another title; when it shares none, `CannotTell`; without a namesake, `None`.

- [ ] **Step 1: Failing tests**
  - `test_a_title_is_found_by_any_id`: by column, key-only id (TVmaze), stored-metadata-only id, second edition's Audible id.
  - `test_ids_naming_two_titles_are_refused`.
  - `test_namesakes_with_comparable_ids_are_different_titles`: two films of one name and year with different TMDB ids → `None`; the same for two recordings of one book.
  - `test_a_namesake_under_another_source_is_refused`.
  - `test_place_uses_no_network`: a scene lookup and provider that raise when called after `resolve` → `place` succeeds and scene numbers are stored.
  - `test_a_taken_folder_is_refused_only_when_asked`: `only_free_folder=True` raises `FolderTaken` after the module's alternates are used up; the ordinary add keeps today's result.
  - Existing discovery and library write tests stay green unchanged.
- [ ] **Step 2: RED**, **Step 3: Implement** (read stored ids without decoding episode catalogs, as `summaries` does), **Step 4: GREEN**, commit `refactor(discovery): resolve a title before the write that adds it`.
- [ ] **Step 5: Checkpoint** — read-only `/simplify` over Tasks 1–4; apply what holds.

---

### Task 5: Request a title

**Files:** Create `src/solarr/title_requests.py`, `tests/test_title_requests.py`; modify `src/solarr/api.py`.

**Interfaces**
- Consumes: `RequestStore`, `RequestDefaultSettings`, `RequestableModule`, `HeldTitleFinder`, `DiscoveryService.resolve/place`, `LibraryDetailService.set_monitoring/set_monitor_new_items`, `AvailabilityGate.held`, `SearchOperationCoordinator.submit`, `TargetRemovalService.removing` and the queued bulk removals.
- Produces:
```python
RefusalCode = Literal["not_requestable", "not_set_up", "kind_not_allowed", "limit_reached"]

class RequestRefused(Exception):
    code: RefusalCode
    left: int | None        # only with "limit_reached"

@dataclass(frozen=True, slots=True)
class Remaining:
    kind: str
    set_up: bool
    weekly_limit: int | None
    left: int | None        # None: no limit

class RequestService:
    def request(self, token: str, kind: str, identifier: MetadataIdentifier,
                parts: Sequence[str] = ()) -> tuple[TitleRequest, ...]
    def remaining(self, user_id: int) -> tuple[Remaining, ...]     # allowed and enabled kinds only
```
`token` rather than an account, so that the write can read the current principal again.

**Order inside the one write**
1. The principal still holds `requests.own`; the media type is on. Otherwise `kind_not_allowed`.
2. The title is not being removed; `find`; for a held one `request_refusal`. Otherwise `not_requestable`.
3. Take out the parts this person already requested of this title. None left → return the existing rows; nothing else happens.
4. The kind is allowed; defaults are set (`not_set_up`); the count of the last seven days plus the parts left fits the limit (`limit_reached` with what is left).
5. Not held: `place(..., only_free_folder=True, item_monitoring=<only requested items>)`, then `set_monitor_new_items(target, False)` for a type with parts.
   Held: `missing` = requested items without a whole file (`ItemFile.incomplete` counts as missing). Empty → no change. Title monitored → `items={missing: True}`. Title unmonitored → `monitored=True`, every other item `False`, `set_monitor_new_items(target, False)`.
6. Record one row per part, or one row.

After the write: submit a search for the requested items that are missing, released, not `incomplete`, not covered by a live acquisition and not held by the `AvailabilityGate`. `SearchBusyError` is logged at info and is no failure.

- [ ] **Step 1: Failing tests** (real stores, stub provider and indexer)
  - `test_a_new_movie_series_or_book_is_added_monitored_and_searched`: folder, profile, only the asked seasons monitored, `monitor_new_items` off, minimum availability `released`.
  - `test_a_held_title_gets_only_its_missing_items`: parametrized: all present (nothing changes, not even monitoring), one missing, folder/profile/tags unchanged.
  - `test_an_unmonitored_title_monitors_only_what_was_asked`: another season marked monitored underneath ends unmonitored; with nothing missing the title stays off.
  - `test_an_incomplete_book_is_monitored_but_not_searched`.
  - `test_an_unreleased_film_is_not_searched`: also for a held title whose own minimum availability is later than the default.
  - `test_repeating_costs_and_changes_nothing`: at the limit; and season 1 stopped by the admin, then 1 and 2 requested → only 2 is counted, monitored and searched.
  - `test_the_limit_at_its_edge`: 3 of 3 fits; asking for 2 with 1 left is refused whole with `left == 1`; a row seven days and one second old no longer counts; a removed title's row still does; a held title counts.
  - `test_simultaneous_requests_cannot_pass_the_limit`: two threads, one left → one succeeds.
  - `test_two_people_requesting_one_season_share_the_title` (Review Focus 2).
  - `test_items_in_flight_are_not_searched_again` (Review Focus 4).
  - `test_permission_is_checked_again_inside_the_write` (Review Focus 5): role, media type and defaults changed while the stub source blocks.
  - `test_every_refusal_reads_the_same_and_leaves_nothing`: each `CannotTell` case, `FolderTaken`, a module refusal, a title being removed, a failing source, an unknown part, a special season, no part for a series → `not_requestable`, no row, no title, no monitoring change, one info log line with the reason.
  - `test_a_failed_add_rolls_everything_back`: `RequestStore.record` raising leaves no title.
  - `test_a_held_partial_season_may_take_a_pack`: the search for its missing episodes accepts a season pack by the profile's rules.
- [ ] **Step 2: RED** — `uv run pytest tests/test_title_requests.py -n0`.
- [ ] **Step 3: Implement**, **Step 4: GREEN**, commit `feat(requests): request a title within the admin's limits`.

---

### Task 6: What became of a request

**Files:** Create `src/solarr/request_status.py`, `tests/test_request_status.py`; modify `src/solarr/{readmodel,unit_import,api}.py`.

**Interfaces — Produces:**
```python
RequestStatus = Literal["removed", "available", "on_hold", "downloading", "searching",
                        "partly_available", "not_out_yet", "not_found_yet"]

@dataclass(frozen=True, slots=True)
class RequestState:
    status: RequestStatus
    so_far: bool                 # available, and listed items are still to come
    files: int                   # items with a whole file
    items: int                   # all listed items of the part
    expected: date | None        # with not_out_yet, when known

@dataclass(frozen=True, slots=True)
class RequestCalendarEntry:
    request: TitleRequest
    on: date
    label: str | None            # the item in its module's words, for a divided title
    available: bool

class RequestStatusService:
    def of(self, requests: Sequence[TitleRequest]) -> Mapping[int, RequestState]
    def calendar(self, user_id: int, start: date, end: date) -> tuple[RequestCalendarEntry, ...]
```
Both leave out requests whose media type is off for the host. The rules and their order are the spec's Status table. "Released" is `not ItemPresence.unreleased` and not held by the `AvailabilityGate`. **On hold** when released items are missing and either an unresolved import journal entry names one, the acquisition covering one is `GRABBED` with `import_failures`, or none of them is monitored (item or title). Zero items is `not_out_yet`.

- [ ] **Step 1: Failing tests**, from real library, journal and acquisition rows:
  - `test_each_status`: one case per row of the table, plus an incomplete book (never `available`) and a season still airing (`available`, `so_far`).
  - `test_the_first_that_applies_wins`: stuck import of a partly held season → `on_hold` with 6 of 10; a running download beside a queued search → `downloading`; an unmonitored film before its release → `not_out_yet`.
  - `test_a_stuck_import_that_resolves_moves_on`.
  - `test_a_failed_download_is_no_hold`.
  - `test_only_the_requested_part_counts`: another season's download or import does not change it, nor does another edition's file.
  - `test_a_request_without_items_is_not_available` (Review Focus 1).
  - `test_calendar_holds_only_what_was_requested`: the window's edges are inclusive; seasons not requested are absent; an audiobook is on its release date; removed titles are absent.
  - `test_requests_and_calendar_never_ask_a_source` (Review Focus 3).
  - `test_a_switched_off_media_type_is_hidden`.
- [ ] **Step 2: RED**, **Step 3: Implement** (share the per-title dating with `LibraryReadModel.calendar`; read each title once, however many seasons were requested), **Step 4: GREEN**, commit `feat(requests): tell what became of a request`.

---

### Task 7: Search and title pages that know nothing of the library

**Files:** Create `src/solarr/request_browsing.py`, `tests/test_request_browsing.py`; modify `src/solarr/api.py`.

**Interfaces — Produces:**
```python
class SourceUnavailable(Exception): ...      # says nothing of why; the log does

@dataclass(frozen=True, slots=True)
class RequestableTitle:
    kind: str
    metadata: MetadataResult
    parts: tuple[ItemGroup, ...] | None
    requests: tuple[TitleRequest, ...]        # the reader's own, matched by any shared id

class RequestBrowser:
    def search(self, user_id: int, kind: str, term: str) -> tuple[MetadataCandidate, ...]
    def title(self, user_id: int, kind: str, identifier: MetadataIdentifier) -> RequestableTitle
    async def poster(self, user_id: int, kind: str, identifier: MetadataIdentifier) -> Artwork
```
`search` needs the media type to be allowed. `title` and `poster` also answer when the person has a request of that kind and id, though the type was taken from them. Otherwise `LookupError`, the same as for an id that does not exist.

Looked-up metadata is kept in memory for 10 minutes, at most 256 titles, apart from the library's. Posters use an `ArtworkService` of their own on `request-artwork/` beside the library's `artwork/`. When two sources list one name and year in a search, the first source's is shown; that choice never looks at the library.

- [ ] **Step 1: Failing tests**
  - `test_answers_do_not_depend_on_the_library`: search, title and poster, serialized, equal between an empty library and one that holds the title with stored metadata, other ids and a cached poster; with a spy, no library store and no library artwork cache is read.
  - `test_the_poster_names_its_media_type`: an id valid for a film asked for as a series → `LookupError`; another person's earlier search changes nothing.
  - `test_a_type_taken_away_keeps_old_requests_readable`.
  - `test_a_failing_source_says_nothing_of_why`: provider error text absent from the exception, present in the log.
  - `test_own_requests_are_found_from_another_source`: requested through TVDB, opened through TMDB.
- [ ] **Step 2: RED**, **Step 3: Implement**, **Step 4: GREEN**, commit `feat(requests): search and title pages from metadata alone`.

---

### Task 8: Routes, the full refusal test, and the CLI

**Files:**
- Create: `src/solarr/routes/requests.py`, `tests/test_request_routes.py`, `docs/adr/0094-requester-role.md`
- Modify: `src/solarr/{api,native}.py`, `src/solarr/routes/kernel.py` (`Runtime`), `packages/cli/src/solarr_cli/{parser,server,commands}.py`, `tests/{test_accounts,test_cli_sync,test_cli_operations}.py`, `docs/adr/{README,0054-user-accounts-and-built-in-roles}.md`; regenerate OpenAPI, SDK and frontend client

**Routes** (operation ids in brackets):

| Route | Access |
| --- | --- |
| `GET /api/v1/requests/search?kind&term` (`searchRequestable`) | `requests.own` |
| `GET /api/v1/requests/titles/{kind}/{namespace}/{value}` (`readRequestableTitle`) and `…/poster` (`readRequestablePoster`) | `requests.own` |
| `POST /api/v1/requests` (`requestTitle`), body `kind`, `namespace`, `value`, `parts: list[str] = []` | `requests.own` |
| `GET /api/v1/requests/mine` (`listMyRequests`), `/remaining` (`readRemainingRequests`), `/calendar?start&end` (`listMyRequestDates`) | `requests.own` |
| `GET /api/v1/requests` (`listRequests`) | `requests.view` |
| `GET` and `PUT /api/v1/requests/defaults` (`readRequestDefaults`, `updateRequestDefaults`) | `settings.manage` |

Refusals: 409 with `{"code": RefusalCode, "message": …, "left": …}`; 404 for an unknown title or a type not allowed; 503 with `{"code": "source_unavailable"}` for `SourceUnavailable`. A Requester's models carry ids by source, never a library owner or key; `listRequests` carries both, the person and the status. The calendar window follows the library calendar's bounds. Poster answers are `Cache-Control: private` with `Vary: Cookie`.

**CLI:** `solarr user add … --role requester [--request KIND=LIMIT …]`, `solarr user set-requests NAME KIND=LIMIT …` with `LIMIT` a number, `unlimited` or `off`; `solarr request list`; `solarr request defaults [KIND --root-folder KEY --profile KEY]`. The `requests.own` operations go into `NO_COMMAND`: they need a signed-in Requester.

- [ ] **Step 1: Failing tests**
  - `EXPECTED_ACCESS` gains the ten routes.
  - `test_a_requester_is_refused_everywhere_else`: signed in as a Requester, call **every** route and method of the native app through `_url`; all answer 403 except an explicit set in the test: the `requests.own` routes, `/session*`, `/session/preferences`, and the API description. A new route fails until someone decides.
  - `test_admin_and_api_key_cannot_request`: 403 on `POST /api/v1/requests`; both read `GET /api/v1/requests`; an editor and a viewer cannot.
  - `test_request_answers_hold_no_library_facts`: walk the JSON of every `requests.own` answer for a held title in a folder with a marker name; neither marker, owner key, profile nor another person's name appears.
  - `test_unrequested_titles_answer_the_same_bytes`: the comparison of Task 7 over HTTP, headers included.
  - `test_refusals_name_their_code_only`: each code, `left` only with the limit.
  - CLI: add with allowances, change them, list requests, read and set defaults; `tests/test_cli_sync.py` green.
- [ ] **Step 2: RED**, **Step 3: Implement**, regenerate.
- [ ] **Step 4:** Write ADR 0094 (separate area, permission nobody else holds, one write, plain columns, refuse rather than guess, statuses not stored); mark 0054 amended.
- [ ] **Step 5: GREEN**, commit `feat(api): request routes and commands`.
- [ ] **Step 6: PR 1 closing** — read-only `/simplify` over Tasks 5–8; whole-branch review on Opus 5.6 high, one fix wave, one re-review; full checks; migration on a private copy of the snapshot, by a means the user allows. Report; push and open the PR only when the user says so.

---

## PR 2: pages

Tasks 10–14: read `DESIGN.md` and `docs/ui-verification.md` first. Texts are short; all go through Lingui.

### Task 9: Say what is already available

**Files:**
- Modify: `src/solarr/{request_status,request_browsing,title_requests,discovery,api}.py`, `src/solarr/routes/requests.py`; `tests/{test_request_status,test_request_browsing,test_title_requests,test_request_routes}.py`; regenerate OpenAPI, SDK and frontend client.

**Interfaces — Produces:**
```python
# request_status.py
@dataclass(frozen=True, slots=True)
class Holding:
    status: Literal["available", "partly_available"]
    so_far: bool  # available, and listed items are still to come
    files: int  # items with a whole file
    items: int  # all listed items that can be requested


class RequestStatusService:
    def holdings(
        self, asked: Mapping[LibraryTarget, Collection[str | None]]
    ) -> Mapping[tuple[LibraryTarget, str | None], Holding]:
        ...
        # Per title and part; part None is the whole title: the items of every part it
        # can be requested by. Left out: no whole file, a title that cannot be read, not held.


# title_requests.py
RefusalCode = Literal[
    "not_requestable", "not_set_up", "kind_not_allowed", "limit_reached", "already_available"
]


# request_browsing.py
class RequestBrowser:
    def search(self, user_id: int, kind: str, term: str) -> tuple[FoundTitle, ...]:
        ...
        # FoundTitle(candidate: MetadataCandidate, holding: Holding | None)


# RequestableTitle gains holding: Holding | None and part_holdings: Mapping[str, Holding]

# routes/requests.py: RequestHoldingResponse(status, so_far, files, items);
# RequestCandidateResponse, RequestableTitleResponse and RequestablePartResponse
# gain holding: RequestHoldingResponse | None
```

**Rules:**
- One rule decides "available", in `request_status.py`, shared by `RequestState` and `Holding`: files exist and nothing released is missing one. `so_far` is available with fewer files than items. "Partly available" for a holding is any other case with at least one whole file, whatever is downloading.
- The whole title's items are `requested_items(target, None)` and those of each group its module presents, so specials never count. No media-type branch.
- **Search** finds held titles the way `DiscoveryService.search` does, by the result's id, in one read for all results, and passes them to `once_per_title`, so that a title two sources list is offered as the held one. Where the type divides nothing and `request_refusal` names a reason for the result's own id (another edition), there is no mark. Holdings are read once per search, and only when a result is held.
- **The title page** uses `HeldTitleFinder.find`; `CannotTell`, a title being removed, or a `request_refusal` for no parts gives no marks.
- **Requesting:** after what the person already requested is taken out, and after allowance and defaults, a new part all of whose items have a whole file refuses the whole request with `already_available`, "This is already available.", before the limit; nothing is recorded, counted, monitored or searched. A part that is available so far, or partly, is requested as before. Where it cannot be told which title is meant, the order stays limit, then `not_requestable`.
- Posters, the calendar and "my requests" do not change. Admins, Editors and Viewers see no difference.

- [ ] **Step 1: Failing tests**
  - `test_request_status.py::test_holdings_follow_the_same_rule_as_requests`, parametrized over a film, a book and a season: complete; one of several missing; released complete with a future episode (`so_far`); no file; an incomplete multi-file book (no mark); only specials on disk (no mark); a file before the release date; the numbers.
  - `test_request_browsing.py`: `test_search_marks_what_is_available` (held complete, partly, without files, not held); `test_two_sources_naming_one_title_show_the_held_one`; `test_a_result_naming_another_edition_is_not_marked`; `test_a_title_marks_each_season`; `test_an_ambiguous_title_is_not_marked`; `test_search_reads_holdings_once` (the facts titles share are read once however many results are held; each held title is read by its key, so one that cannot be read leaves the others marked). `test_answers_do_not_depend_on_the_library` becomes `test_only_the_marks_depend_on_the_library`: equal once the holdings are taken out, and the library's artwork is not read.
  - `test_title_requests.py`: `test_what_is_complete_is_refused_and_costs_nothing` (each kind; also at the limit, which must not answer `limit_reached`); `test_one_complete_season_refuses_the_whole_request`; `test_a_season_available_so_far_can_be_requested`; `test_repeating_an_own_request_that_became_available_still_answers_it`. Tests that requested a complete held title change to the refusal; name each in the report.
  - `test_request_routes.py`: `test_request_answers_hold_no_library_facts` stays, with the marks present; `test_unrequested_titles_answer_the_same_bytes` keeps poster, calendar and "mine" only; the new code and its sentence.
- [ ] **Step 2: RED**, **Step 3: Implement**, regenerate. Module docstrings that say nothing looks at the library are corrected.
- [ ] **Step 4: GREEN**, commit `feat(requests): say what is already available`.

---

### Task 10: A shell that is closed to a Requester by default

**Files:** Modify `frontend/src/router.tsx`, `frontend/src/routes/{__root,index,calendar,preferences}.tsx`, `frontend/src/shell/{navigation.ts,app-shell.tsx,command-palette.tsx,start-link.tsx,session-gate.tsx}`, `frontend/src/api/{accounts,queries}.ts`, `frontend/src/features/interface-page.tsx`; tests beside them; create `frontend/src/routes/-requester-access.test.tsx`, `frontend/src/api/session-sync.ts` and its test.

The two request route files that Task 11 fills are created here as thin placeholders, so that the marked set can be tested.

**Interfaces — Produces:** `StaticDataRouteOption.requester?: true` marks a route a Requester may open; `isRequester(session): boolean` (`requests.own` held); `sessionIdentity(session): string` from account id and sorted permissions; `announceSignIn()` and `useSessionSync()` in `session-sync.ts` over a `BroadcastChannel('solarr-session')`.

- [ ] **Step 1: Failing tests**
  - `every route is closed unless marked`: walk the route tree; the marked set is exactly `/`, `/requests`, the request title route, `/calendar`, `/preferences`.
  - `a library link shows the ordinary not-found page`: for a held and an unknown title, same markup, and no request leaves the browser for it.
  - `the start page and brand link open Requests`; `the menu holds Requests and Calendar only`; no ⌘K, also by keyboard; no change feed or activity request is made; Preferences shows password, date and appearance, without start page and notices.
  - `another identity drops every read`: the session answer changes account or permissions → the query cache is emptied before anything renders; a sign-in in another tab makes this one ask for its session and do the same.
- [ ] **Step 2: RED** (`./node_modules/.bin/vp -C frontend run test`), **Step 3: Implement** (the check runs before a route's loader), **Step 4: GREEN**, commit `feat(web): close the app to a Requester by default`.

---

### Task 11: The Requester's pages

**Files:** Create `frontend/src/features/requests/{my-requests-page,request-title-page,request-calendar,request-status}.tsx` with tests, `frontend/src/routes/requests.index{,.lazy}.tsx`, `frontend/src/routes/requests.$kind.$namespace.$value{,.lazy}.tsx`; modify `frontend/src/routes/calendar{,.lazy}.tsx`, `frontend/src/api/{reads,queries}.ts`, the message manifest.

- **Requests:** the media type switch (allowed types only), search, what is left, and the list with status. Results replace the list while a term is entered; each says "Available", "Available so far" or "Partly available" where the host does. A type not set up shows "Movie requests are not set up yet. Ask your admin." in place of its search. No allowed type: the list only, with "Your admin has not switched on any requests for you."
- **Title:** what the spec's table names. TV: season checkboxes; those already requested show their status instead of a box, and those that are complete show "Available" instead of one; the button says how many are chosen, and is off with none or more than are left. Others: one button, or "Available" in its place when complete. Under "Available" stands "Can't find it? Ask your admin." once per page.
- **Status:** "Available", "Available so far", "On hold · Ask your admin.", "Downloading", "Searching", "Partly available", "Not out yet · 4 March 2027", "Not found yet", "Removed"; a season adds "6 of 10 episodes". Never by colour alone.
- **Calendar:** the existing calendar components over `listMyRequestDates`, without search buttons.
- All three poll every 15 seconds while visible.

- [ ] **Step 1: Failing tests:** each status text; the request flow for a film and for two seasons; the limit's edge and singular/plural; each refusal code's text, where `already_available` also reads the title again; the marks in search and on the page, and that nothing complete can be chosen; a source that is unavailable leaves the list usable; no polling in a hidden tab; a title with no year, poster or description; keyboard order and focus after requesting.
- [ ] **Step 2: RED**, **Step 3: Implement** by reusing the poster, search-result and calendar components (split a component where it reads the library itself), **Step 4: GREEN**, commit `feat(web): pages for requesting and following titles`.

---

### Task 12: The admin's side

**Files:** Modify `frontend/src/features/{users-page,general-page}.tsx`, `frontend/src/shell/navigation.ts`, `frontend/src/routes/requests.index.lazy.tsx`; create `frontend/src/features/requests/all-requests-page.tsx`; tests beside them.

- [ ] **Step 1: Failing tests**
  - Users: Requester in both role pickers; the three-column form with the defaults filled in; "No limit" disables its number; media types that are off are not listed; the "They can see / can't see" summary for **each** role; a link to Settings → General → Requests while a ticked type is not set up; changing someone to Requester says that it signs them out; the role's summary has the spec's words.
  - General → Requests: folder and profile per enabled type, both unset at first, profiles of the type's own quality domain only; a deleted choice reads as unset.
  - All requests: person, title and part, status, date, newest first, each linking to the title; a removed title has no link; nothing to press. In the menu only with `requests.view` and once a Requester or a request exists.
- [ ] **Step 2: RED**, **Step 3: Implement**, **Step 4: GREEN**, commit `feat(web): manage Requesters and see their requests`.

---

### Task 13: Anime goes to its own folder

`main` has been reorganised since Task 12 (ADR-0096); the paths of Tasks 13 and 14 are the new ones.

**Files:** Create `src/solarr/media/tv_anime.py` with its test; modify `src/solarr/media/{requesting,tv,movie,audiobook}.py`, `src/solarr/library/media_types.py`, `src/solarr/requests/{settings,service}.py`, `src/solarr/api/{requests,services}.py`, `packages/cli/src/solarr_cli/{parser,server}.py`, `frontend/src/features/general-page.tsx`, `frontend/src/api/{reads,mutations}.ts`; tests beside them; regenerate OpenAPI, SDK, client and catalogs.

**Interfaces — Produces:**
```python
# media/requesting.py, RequestableModule
def request_variant(self, metadata: MetadataResult) -> str | None:
    ...
    # Which of the type's variants a title is, None for an ordinary one.


# media/tv_anime.py, shared with #140, which creates the same file on its own branch
def looks_like_anime(metadata: MetadataResult) -> bool: ...


# MediaTypeDescriptor
request_variants: tuple[str, ...] = ()  # TV: ("anime",)


# request_settings.py
def get(self, kind: str, variant: str | None = None) -> RequestDefaults | None: ...
def set(
    self,
    kind: str,
    *,
    root_folder_key: str | None,
    profile_key: str | None,
    variant: str | None = None,
) -> None: ...


# routes: RequestDefaultsResponse.variants: list[RequestVariantDefaultsResponse(variant, root_folder_key, profile_key)]
#         RequestDefaultsBody.variant: str | None = None
```

**Rules:**
- TV has one variant, `anime`: a series with the genre "Anime", or with the genre "Animation" and Japanese as its original language (the existing `original_language` helper). Genres compare without case. Movies and audiobooks have none.
- A variant's folder and profile are each optional. One that is unset, deleted or of another quality domain falls back to the media type's own. A type is set up by its own pair alone; a variant never sets it up nor blocks it.
- The variant decides only where a **new** title is added. A held title keeps its folder and profile. Limits, statuses and everything a Requester sees are unchanged, and no answer names the variant to them.
- Core asks the module and never names "anime" or TV. Settings keys: `requests.root_folder.<kind>.<variant>` and `requests.profile.<kind>.<variant>`. An unknown variant is a 422.
- The log line of a request names the folder it was added to.
- **General → Requests:** under TV a second pair "Anime (optional)", whose empty choice reads "Same as TV". CLI: `solarr request defaults series --variant anime --root-folder KEY --profile KEY`; the listing shows variants.

- [ ] **Step 1: Failing tests:** the detection table (genre in any case; animation with Japanese as "ja", "jpn", "Japanese"; animation in English; Japanese live action; no genres; no language); a requested anime series added with the anime pair, with only one of the two set, and with a deleted anime folder; an ordinary series; a further season of a held anime series kept in the TV folder; TV unset with anime set answers `not_set_up`; settings of one variant do not touch the type's pair; the API and CLI round trip; the form saves, clears and falls back; `test_request_answers_hold_no_library_facts` still holds.
- [ ] **Step 2: RED**, **Step 3: Implement**, regenerate, **Step 4: GREEN**, commit `feat(requests): give anime a folder and profile of its own`.

---

### Task 14: Browser checks, guide, changelog

**Files:** Modify `tools/ui_verify.py` and its checks, `docs/{ui-verification,setup}.md`, `PLAN.md` if its scope text excludes requests; create `docs/changelog/requester-role.md`.

- [ ] **Step 1:** `--role requester`, and checks `requests`, `request-title`, `request-calendar`, `requester-library-link`, `requester-form`, `requests-admin`, each at desktop and phone width and by keyboard; `role-access` covers the fourth role. `tools/check_web_verify_labels.py` is green.
- [ ] **Step 2:** Run them; look at every screenshot against `DESIGN.md`. Keep a set for the pull request (the user asked for all of it), at 1440 and 390 px, synthetic data only. Requester: the menu; the start page with every status; search with its marks; a film that can be requested, is available, was requested; a series with complete, partial, airing, requested and open seasons; limit reached; type not set up; already available; source unavailable; calendar; a library link; preferences. Admin: the users table; adding a Requester; making someone one; editing limits; what each role sees; General → Requests with the anime pair; everyone's requests; the menu entry.
- [ ] **Step 3:** Setup guide: how to add a Requester, the full shown/not shown table, the defaults and the anime pair, the limits, that search says what is available, also for a title in a folder the person may not open in the media server, and that further seasons of a series stay in its folder, that season packs may replace worse episodes, and that posters a browser cached before this version stay until its cache is cleared. Changelog entry in the README's format.
- [ ] **Step 4: PR 2 closing** — read-only `/simplify` over Tasks 9–14; whole-branch review on Opus 5.6 high, one fix wave, one re-review; full checks. Report; push and open the PR only when the user says so.
