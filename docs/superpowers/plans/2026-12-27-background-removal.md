# Background Removal Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Removing titles runs in the background on the host, never stalls other work, and frees the selection as soon as it starts.

**Architecture:** `TargetRemovalService` unlinks files one write at a time before its existing final write. A new in-memory `LibraryRemovalRunner` runs removals on one worker behind `/api/v1/library-removals`. The web client starts one, clears the selection, and follows it from a notice in the root shell.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy/SQLite, pytest; React 19, TanStack Query, Lingui, Vitest.

**Spec:** `docs/superpowers/specs/2026-12-27-background-removal-design.md`

## Global Constraints

- No `if is_tv:` or media-kind branch in core.
- `solarr_cli` and `solarr_sdk` never import the application.
- Generated code is never edited by hand.
- `/sonarr/api/v3` and `/radarr/api/v3` behavior is unchanged.
- Existing native removal routes keep their response shapes; `delete_files` defaults to `false`.
- Pause between files: 5 ms. Finished removals kept: 20. Poll: 1 s, only while one runs.
- Strict `ty`; tests observe public behavior (`docs/development.md`, "Test contracts").
- Every message goes through `frontend/src/i18n/message-manifest.ts`.

## Review Focus

1. An import lands while its title is being deleted: the new file is deleted too (Task 1).
2. A title is ticked while the start request is in flight: it stays selected (Task 5).
3. A poll already in flight answers after a removal starts, without it: no false "stopped" notice (Task 4).
4. The page is reloaded mid-removal: the notice returns; removals that finished earlier do not reappear (Task 4).
5. The same title is in two removals: the second reports it as failed and still removes its others (Task 2).

## Files

| File | Responsibility |
| --- | --- |
| `src/solarr/library.py` | two-pass deletion, per-file progress |
| `src/solarr/library_removals.py` (new) | runner and its state |
| `src/solarr/routes/library_removals.py` (new) | the three routes |
| `src/solarr/api_models.py`, `routes/kernel.py`, `api.py` | response models, `Runtime` field, wiring, shutdown |
| `packages/cli/src/solarr_cli/commands.py` | `removal` commands |
| `frontend/src/api/removals.ts` (new) | query, start mutation, types |
| `frontend/src/features/removal-notices.tsx` (new) | app-wide notice |
| `frontend/src/features/{bulk-edit,library-page,target-actions,wanted-page,queue-actions}.tsx` | selections |

---

### Task 0: Issue and decision record

- [ ] Open one issue (`bug`, `ux`, `in progress`) with the spec's three problems, generic reproduction steps, and the "What you see" list as acceptance. No instance data.
- [ ] Write `docs/adr/0088-background-library-removal.md` from the spec's Approaches and How it works. It amends ADR-0045 (deletion in two passes; the Library UI's contract is now the background route) and builds on ADR-0076. Add a pointer in 0045 and index 0088 under "Media, host and persistence".
- [ ] Commit: `docs(adr): record background library removal`

### Task 1: Delete files without holding the host

**Files:** Modify `src/solarr/library.py`; test `tests/test_library_file_removal.py`

**Interfaces — Produces:**
- `FileProgress = Callable[[int, int], None]` (files handled, files recorded). It is called with `(0, total)` first, then after each file, outside the write lock. An exception it raises stops the removal before the next file.
- `remove_owned(target, *, delete_files=False, on_file: FileProgress | None = None)`; the same new argument on `remove`.
- `TargetRemovalService.title_of(target: LibraryTarget) -> str`: empty when unknown.

- [ ] **Step 1: Write failing tests**, using the existing `_service` and `_file` helpers and two recorded `SERIES` files:
  - `test_another_write_lands_between_two_files_of_one_title`: the first `on_file` call after a file starts a thread that runs `writes.run(...)` and waits up to 5 s for it. Assert the write finished while `episode-2.mkv` still exists.
  - `test_records_stay_until_every_file_is_gone`: at `on_file(1, 2)`, `len(files.list(SERIES)) == 2` and `episode-1.mkv` is gone. At the end both statuses are `deleted` and `files.list(SERIES) == ()`.
  - `test_a_file_imported_during_deletion_is_deleted_too`: `on_file(1, 1)` writes and records an `s01e02` file. Afterwards that file is gone and `outcome.removed is True`.
  - `test_a_stopped_removal_can_be_finished_later`: `on_file` raises `RuntimeError` at `(1, 2)`. The title and both records remain; a second `remove_owned` returns `removed is True`.
- [ ] **Step 2:** `uv run pytest -n0 tests/test_library_file_removal.py`. Expected: the new tests fail on the unknown argument `on_file`.
- [ ] **Step 3: Implement.** With `delete_files`, before today's `run()`: list the target's files, then for each one call `_delete_file(..., allow_target_siblings=True)` in its own `self._writes.run`, call `on_file`, and `time.sleep(0.005)` with the lock released. Forget no record here. Keep today's final `run()`; where it answers `already_missing` for an item the first pass `deleted`, report `deleted`.
- [ ] **Step 4:** Rerun. All pass, including the unchanged shared-path (`["deleted", "already_missing"]`), partial-failure and subtitle tests.
- [ ] **Step 5: Mutation check** (deletion is a data-integrity path; follow "Prove a test catches its bug"). Each mutant must fail at its own assertion: one write around the whole pass; records forgotten in the first pass; final pass skipping files the first pass did not see.
- [ ] **Step 6:** Commit: `fix(library): let other work through while a title's files are deleted`

### Task 2: The runner

**Files:** Create `src/solarr/library_removals.py`, `tests/test_library_removals.py`

**Interfaces — Consumes:** Task 1's `remove_owned(..., on_file=)` and `title_of`. **Produces:**

```python
class RemovalTitleState(StrEnum):
    PENDING = "pending"
    REMOVING = "removing"
    REMOVED = "removed"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class RemovalTitle:
    target: LibraryTarget
    title: str
    state: RemovalTitleState = RemovalTitleState.PENDING
    files_done: int = 0
    files_total: int = 0
    failed_files: tuple[FileRemovalOutcome, ...] = ()
    error: str | None = None


@dataclass(frozen=True, slots=True)
class LibraryRemoval:
    id: str  # uuid4().hex, unique across restarts
    created: datetime
    delete_files: bool
    titles: tuple[RemovalTitle, ...]
    ended: datetime | None = None


class LibraryRemovalRunner:
    def __init__(self, removals: TargetRemovalService, *, keep_finished: int = 20) -> None: ...
    def start(
        self, targets: Sequence[LibraryTarget], *, delete_files: bool = False
    ) -> LibraryRemoval: ...
    def get(self, removal_id: str) -> LibraryRemoval: ...  # LookupError when unknown
    def list(self) -> tuple[LibraryRemoval, ...]: ...  # oldest first
    def shutdown(self) -> None: ...
```

- [ ] **Step 1: Write failing tests** against a real `TargetRemovalService`:
  - `test_start_answers_before_any_file_is_deleted`: with another thread holding `writes.run`, `start` returns within 1 s, `ended is None`, every title `pending`.
  - `test_each_title_keeps_its_own_outcome`: one title's folder is read-only. States are `failed` and `removed`; `failed_files` holds only the failed file, with its error.
  - `test_an_unexpected_error_fails_one_title_and_the_rest_continue`: an owner's drop raises `RuntimeError("boom")`. That title is `failed`, the next `removed`, and the error is logged with its traceback.
  - `test_a_title_in_two_removals_fails_only_in_the_second`: the second removal's other title is still `removed`.
  - `test_shutdown_stops_at_the_next_file`: the title being removed stays in the library, later titles stay `pending`, and `start` then raises `RuntimeError`.
  - `test_empty_and_repeated_targets_are_refused`: `ValueError` for each.
  - `test_only_the_newest_finished_removals_are_kept`: with `keep_finished=2`, three finished leave the last two; a running one is never dropped.
- [ ] **Step 2:** Run the file. Expected: import error.
- [ ] **Step 3: Implement** with a one-worker `ThreadPoolExecutor` and a lock around a dict of frozen snapshots. `start` returns the snapshot taken before scheduling. `on_file` updates progress and raises a private exception once closing. Log start and finish at info with id and counts, each failed title at warning with its target.
- [ ] **Step 4:** Run: all pass. `uv run ty check`: clean.
- [ ] **Step 5:** Commit: `feat(library): run removals in the background`

### Task 3: API, SDK and CLI

**Files:** Create `src/solarr/routes/library_removals.py`; modify `api_models.py`, `routes/kernel.py`, `api.py`, `commands.py`, `docs/cli.md`; tests `tests/test_library_removals.py`, `tests/test_accounts.py`, `tests/test_cli_operations.py`; regenerate `openapi.json`, the SDK and the web client.

**Interfaces — Consumes:** `LibraryRemovalRunner`. **Produces:**
- Operations `startLibraryRemoval`, `listLibraryRemovals`, `getLibraryRemoval`; request body is the existing `BulkRemovalBody`; `Runtime.library_removals`.
- `LibraryRemovalResponse`: `id`, `state` (`"running" | "finished"`), `created`, `ended`, `delete_files`, `total`, `removed`, `failed`, `titles`.
- `LibraryRemovalTitleResponse`: `target`, `owner`, `key`, `title`, `state`, `files_done`, `files_total`, `failed_files: list[FileRemovalOutcomeResponse]`, `error`.

- [ ] **Step 1: Write failing tests:**
  - API: POST answers 202 with `state == "running"`; polling its id reaches `finished`, `removed == 1`, and the media file is gone. Unknown id: 404. No targets: 422.
  - Add the three routes to the permission map in `tests/test_accounts.py`: POST `library.manage`, both GETs `library.read`.
  - CLI, through a real process: `removal start OWNER/KEY --delete-files`, then `removal show ID` until finished; `removal show` exits 1 and names a title that failed. Add `("removal", "list")` to the offline-refusal cases.
- [ ] **Step 2:** Run them. Expected: 404s and unknown commands.
- [ ] **Step 3: Implement** the routes and three `HttpCommand` entries. Shut the runner down in `api.py` just before `jobs.shutdown()`.
- [ ] **Step 4: Regenerate:** `uv run python tools/export_native_openapi.py`, `uv run python tools/generate_python_sdk.py`, `pnpm --dir frontend generate:api`.
- [ ] **Step 5:** Run those tests with `tests/test_cli_sync.py`: pass. Document `removal` in `docs/cli.md`, saying when to prefer it to `bulk-remove`.
- [ ] **Step 6:** Commit: `feat(api): start and follow library removals`

### Task 4: Follow removals on every page

**Files:** Create `frontend/src/api/removals.ts`, `frontend/src/features/removal-notices.tsx`, `removal-notices.test.tsx`; modify `routes/__root.tsx`, `message-manifest.ts`

**Interfaces — Consumes:** Task 3's generated client. **Produces:**
- `libraryRemovalsQuery()`: key `['library-removals']`, data `readonly LibraryRemoval[]` (the response in camelCase), refetched every 1 s while any is running.
- `useStartRemoval(): UseMutationResult<LibraryRemoval, Error, { targets: readonly string[]; deleteFiles: boolean }>`, never retried.
- `<RemovalNotices />`, mounted beside `ActivityCenter` for `library.manage`.

Copy: "Removing {title}"; "Removing {current} of {total} titles"; "{done} of {total} files deleted"; "{title} was removed."; "{title} was not removed."; "The removal stopped because Solarr restarted. Titles still in your library were not removed." Several titles finishing reuse `library.selection.remove.outcome`; file failures reuse `target.remove.file.failed`.

- [ ] **Step 1: Write failing tests:**
  - A running removal shows its progress, and the file count for the title being removed.
  - On finish: a clean receipt expires; one with a failure persists and shows the title, path and reason.
  - A removal already finished in the first answer shows nothing; one running in it is followed.
  - A followed removal missing from a later successful answer shows the "stopped" notice; a failed poll does not.
  - A list request in flight when a start succeeds, answering without the new removal, shows no "stopped" notice.
  - On finish, `library`, `calendar`, `history`, `wanted`, `release-candidates` and `metadata-search` are invalidated and each removed title's `target` query is dropped.
- [ ] **Step 2:** `./node_modules/.bin/vp -C frontend test run removal-notices`. Expected: module not found.
- [ ] **Step 3: Implement.** Follow any id once seen running. On start, `await cancelQueries` for the list, then add the answer with `setQueryData`, then invalidate. Draw with `ToastStack` and `ToastCard`.
- [ ] **Step 4:** Run: pass. In `frontend/`, `pnpm i18n:extract && pnpm i18n:compile`.
- [ ] **Step 5:** Commit: `feat(ui): follow removals from every page`

### Task 5: Clear the library selection on start

**Files:** Modify `bulk-edit.tsx`, `library-page.tsx`, `target-actions.tsx`, `api/mutations.ts`, `api/reads.ts`; tests `bulk-edit.test.tsx`, `library-page.test.tsx`, `target-page.test.tsx`

**Interfaces — Consumes:** `useStartRemoval`, `libraryRemovalsQuery`. **Produces:** `BulkEditPanel`'s `onRemoved` becomes `onStarted(targets: readonly string[])`.

- [ ] **Step 1: Write failing tests**, replacing the two bulk-removal tests:
  - Confirming posts to `/api/v1/library-removals`; once accepted, "2 titles selected" is gone while the removal still runs.
  - With one removal running, another title can be selected and removed: two POSTs.
  - A title ticked while the POST is pending stays selected.
  - A refused POST keeps the selection and shows the reason.
  - In poster, list and table view, a title being removed says "Removing…", its box is disabled, and select-all, row click and Shift-range skip it. If it fails, it is selectable again.
  - From a title's page, an accepted start opens the library; a refused one stays and shows the reason.
- [ ] **Step 2:** Run the three files; the new tests fail.
- [ ] **Step 3: Implement.** `LibraryPage` derives the set being removed from unfinished removals, excluding titles that already failed, and passes it to `Rows`; the shown selection excludes it. Delete `useBulkRemoveTargets`, `useRemoveTarget`, `toBulkRemovalResult` and their types once unused.
- [ ] **Step 4:** Run: pass.
- [ ] **Step 5:** Commit: `fix(ui): free the library selection when a removal starts`

### Task 6: The same rule on Wanted and Downloads

**Files:** Modify `wanted-page.tsx`, `queue-actions.tsx`; tests `wanted-page.test.tsx`, `actions.test.tsx`

- [ ] **Step 1: Write failing tests:**
  - Wanted: after a search where every title started, nothing is selected. After one refusal, only the refused title is selected.
  - Downloads: once removal is confirmed the selection is empty while the first DELETE is pending; the receipt still names every outcome.
- [ ] **Step 2:** Run: they fail.
- [ ] **Step 3: Implement.** `WantedActions` gains `onStarted(targets: readonly string[])`, called with outcomes whose `error` is null. `QueueSelection` calls `onClear()` when `removeEvery` begins. Update the comment citing Sonarr's kept selection, the assertion at `wanted-page.test.tsx:198`, and the paging test at `:340`, which must trigger its refetch without relying on a kept selection.
- [ ] **Step 4:** Run: pass.
- [ ] **Step 5:** Commit: `fix(ui): clear Wanted and Downloads selections once work starts`

### Task 7: Document, verify, review

- [ ] `DESIGN.md`, long selectable lists: a selection clears once its work has started; titles being removed are marked and not selectable; background progress follows the reader across pages.
- [ ] `docs/changelog/background-removal.md`: `Added` for the API and CLI, `Changed` for Wanted, `Fixed` for timeouts, host stalls and the locked selection.
- [ ] Run `tools/git-hooks/pre-push --full`. Expected: every gate passes.
- [ ] Browser check with the `solarr-ui-verify` skill at desktop and 390px, and by keyboard: start a removal, select and remove more, reload mid-run. Keep screenshots for the pull request.
- [ ] Have the `code-reviewer` agent review the branch, pointing it at Task 1's two passes and Task 4's follow logic. Fix real findings and rerun affected checks.
- [ ] Commit: `docs: describe background removal`. Open the pull request when asked, with `Closes #N`.
