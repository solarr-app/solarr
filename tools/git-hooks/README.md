# Local push checks

Install with `tools/git-hooks/install.sh`. A push scans added lines in outgoing
commits. Install Gitleaks or run Docker. Scanner errors, unavailable scanners
and unreadable Git ranges block the push. For a new branch, only the destination's
remote-tracking refs are excluded.

The fast checks sync locked dependencies and run Python and frontend formatting,
lint and type checks, OpenAPI and generated client/SDK checks, and the browser
spec copy check. These use the working tree, so uncommitted changes count.
A Python environment refresh can trigger the application's Hatch build hook.

```bash
tools/git-hooks/pre-push          # fast checks
tools/git-hooks/pre-push --full   # also run tests and builds
```

A manual run has no pushed refs, so it scans no commits. CI runs `--full` on pull
requests and pushes to main in `solarr-app/solarr`, and scans their commits too: a
push from a clone without the hook is caught there. By then a secret is public, so
replace it as well as removing it.
Run `--full` locally for equivalent coverage in other clones. The full command runs
frontend tests, builds and validates browser assets before the Python host tests
use them, then builds the application wheel.

Within a checkout, gates run sequentially and stop on the first failure, printing live output,
elapsed time and the failing exit status. Successful Vite+ tasks still use
their existing cache. Failures are not retried, with one exception below.

Pytest runs with one worker per core, at most eight, in full mode. A machine
with faulty memory can crash serial runs too. When every
failure in a parallel run is an xdist worker crash, the hook reruns exactly
those tests serially and prints that it did. A run with any assertion failure,
a run xdist stopped at its worker-restart limit, a serial run, and any failure
in the rerun all still fail the full run. Choose the worker count, or 0
for serial:

```bash
SOLARR_HOOK_PYTEST_WORKERS=4 tools/git-hooks/pre-push --full
SOLARR_HOOK_PYTEST_WORKERS=0 tools/git-hooks/pre-push --full
```

### Python tests in CI

[CI](../../.github/workflows/ci.yml) starts two [runners](../../.github/workflows/ci-runner.yml)
in parallel, beside a `frontend` job that runs the frontend check and tests.
Both runners build and validate the frontend from the same commit before
pytest. The primary also runs the other checks and the wheel build. Only the
`frontend` job saves the Vite task cache. The final `gates` job requires all
three to pass before saving a Python pass marker.

Each runner collects the entire suite. The [root conftest](../../conftest.py)
assigns whole files, longest first, to the runner with less to do, from the
seconds recorded in [pytest_durations.json](../pytest_durations.json). A file
without a recorded time counts as average, so a new test file needs no entry.
Files containing documentation readers always go to the primary so
that a cache hit on the secondary cannot skip those checks. The runners
report their shard number and a digest of the complete test ID list. A
duplicate ID, missing shard or different full collection fails CI.

When the two runners drift apart, record the times again on an otherwise idle
machine and commit the file: `uv run pytest -n 4 --solarr-record-durations`.
A run of some whole files updates only their entries; a failed run saves nothing.

To reproduce either group after building the frontend, run
`uv run pytest --solarr-shard 0` or `uv run pytest --solarr-shard 1`.
The hook passes this option from `SOLARR_HOOK_PYTEST_SHARD` in full mode.
Leave it unset for normal local checks: setting it skips the frontend check
and tests. Run pytest in the foreground so
that interruption tests get the normal SIGINT handler.

CI skips Python tests whose result is already known. `tools/pytest_fingerprint.py`
hashes every tracked file except documentation: `docs/`, `.agents/`, the issue
templates and the Markdown files at the root. When that hash already passed with the same runner image and uv, CI sets
`SOLARR_HOOK_PYTEST_DOCS_ONLY=1` on the primary and only the tests marked
`reads_docs` run. The secondary stops after a cache hit. Any
other change runs the whole suite. A test that opens documentation without the
marker fails. Mark by hand a test that reads it in a subprocess, or only checks
that it exists. Local runs
use no such cache.

A CLI subprocess also segfaulted during a serial run. Tolerating a crashed
worker does not mean the underlying native crash is fixed. The hook enables
`PYTHONFAULTHANDLER=1` for Python processes and their children so subsequent
crashes include diagnostic stacks and still fail the full run.
Crashes that recur in unrelated programs suggest a host fault: test the memory.

A per-worktree `flock` lock refuses overlapping hook runs that would share
dependencies and build output. It releases automatically when the processes
exit; the lock file itself is intentionally retained. This does not lock
manual builds or editors, so avoid rebuilding the frontend during checks.

Run with normal development permissions: uv/pnpm need their user caches,
tests bind loopback sockets, and Vite+ task caching needs process tracing.
Sandbox permission failures are environment failures, not flaky assertions.
No credentials or registry overrides are added by the hook.

The explicit emergency bypass remains `SOLARR_SKIP_HOOKS=1 git push`.
