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

Gates run sequentially and stop on the first failure, printing live output,
elapsed time and the failing exit status. Successful Vite+ tasks still use
their existing cache. Failures are not retried, with one exception below.

Pytest runs with one worker per core, at most eight, in full mode (about one
minute with eight, against six serially). A machine with faulty memory can crash serial runs too, so a serial run does not avoid that. When every
failure in a parallel run is an xdist worker crash, the hook reruns exactly
those tests serially and prints that it did. A run with any assertion failure,
a run xdist stopped at its worker-restart limit, a serial run, and any failure
in the rerun all still fail the full run. Choose the worker count, or 0
for serial:

```bash
SOLARR_HOOK_PYTEST_WORKERS=4 tools/git-hooks/pre-push --full
SOLARR_HOOK_PYTEST_WORKERS=0 tools/git-hooks/pre-push --full
```

CI skips Python tests whose result is already known. `tools/pytest_fingerprint.py`
hashes every tracked file except documentation: `docs/`, `.agents/`, the issue
templates and the Markdown files at the root. When that hash already passed with the same runner image and uv, CI sets
`SOLARR_HOOK_PYTEST_DOCS_ONLY=1` and only the tests marked `reads_docs` run. Any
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
