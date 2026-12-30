# Ongoing development

Solarr now develops through small feature, bug and UX slices. The phase plans
and automated campaigns are historical evidence. This workflow keeps current
work discoverable without growing another session transcript.

For a larger UX/UI review or a batch of findings, start with
the local [$review-to-issues skill](../.agents/skills/review-to-issues/SKILL.md):
capture evidence, group findings,
create issues and track each outcome through verification.

For real-browser verification, use the local
[$solarr-ui-verify skill](../.agents/skills/solarr-ui-verify/SKILL.md) and
[focused check command](ui-verification.md).

To retake the README's screenshots after a visible UI change, run
`uv run python -m tools.readme_screenshots`. It fills a throwaway host with a demo
library, so it needs network access and ImageMagick. It needs no TMDB key: it reads
TMDB with the token Solarr ships ([ADR-0083](adr/0083-default-metadata-sources.md)). If
that token is busy or refused, set `SOLARR_SCREENSHOTS_TMDB_API_KEY` to your own key.

For persistent interactive testing with download clients, Prowlarr and local
metadata/indexers, use the [local development lab](../docker/dev/README.md).

## Work on an issue

Invoke the local [$solarr-feature-slice skill](../.agents/skills/solarr-feature-slice/SKILL.md)
with an issue number or concrete request, for example
`$solarr-feature-slice implement #42`. It follows the workflow below.

1. Pick the requested issue from the [issue tracker](https://github.com/solarr-app/solarr/issues). A concrete
   user request can start a new slice immediately. Read DESIGN.md for UI work
   and relevant ADRs for changed contracts.
2. State the user problem, intended outcome and observable acceptance. For a
   bug, include reproduction and expected/actual behavior. For UX, name the
   journey, observed friction and a target such as fewer steps or clearer state.
   Assign yourself or label the issue `in progress` when implementation begins.
3. Implement across the owning layers. If the UI needs a new host capability,
   include its domain/storage/native API/client work. Settle changed contracts
   before depending on them; record consequential choices as described below.
4. Verify acceptance with targeted regressions and applicable lint, types
   and generated-contract checks. UI changes need focused desktop/phone and
   keyboard checks, including relevant loading/empty/error states. Behavior
   changes receive one bounded independent review; a second review runs only
   when the first finds a high-severity issue, and covers that fix. Pushes run fast checks.
   CI splits the Python tests across two runners, beside a job for the frontend
   tests, on pull requests and main in `solarr-app/solarr`. Locally,
   `tools/git-hooks/pre-push --full` covers all of them.
   When only documentation changed, it runs just the Python tests that read it
   ([how](../tools/git-hooks/README.md)).
   Full distribution qualification runs for releases or changes
   that invalidate that evidence. Documentation-only changes use link,
   reference and preservation checks.
5. Close the issue when acceptance passes, with a commit or durable evidence
   link. Put unrelated findings in short new issues.
   Human acceptance stays open until the human evidence is recorded.

## Keep the CLI in step with the API

`solarr` is a native client, and operators and agents on a host use it instead of
raw HTTP. A slice that adds or changes an `/api/v1` route keeps it in step:

- **Add the command in the same slice** when the route does something an operator
  would do from a shell. Check: the slice's outcome can be reached with `solarr`
  calls alone. A thin command is one entry in `packages/cli/src/solarr_cli/commands.py`, which gives
  its parser, request and help together, and names the SDK model of a body it composes; a small `shape` covers a body that does not
  map field by field. Hand-write one only when it has logic the table cannot state,
  such as a secret's source or an offline form.
- **Regenerate the SDK** with `uv run python tools/generate_python_sdk.py` after a route
  or its schema changes; the CLI builds its bodies from those models (ADR-0072). A
  command that needs the host's database goes in `src/solarr/cli.py` instead.
- **Leave a route without a command only with a reason.** `tests/test_cli_sync.py`
  fails on any route that is neither a command nor listed there: `NO_COMMAND` for one
  client's rendering (page projections, artwork, event streams, browser sessions),
  or a reason stated beside it, as the API key's routes have.
- **Change the command with the route.** A renamed or new request field changes the
  command's arguments in the same commit. JSON output is the host's answer unchanged,
  so commands do not reshape a response. Text output needs nothing: a generic layout covers a
  new command, and a list people read often can choose its `columns` in the table.
- **Test through a real process against a real host**, as `tests/test_cli_operations.py`
  does: assert what the host received or stored, and feed one command's printed JSON
  to the next where a workflow chains them. Assert a host-only command's offline
  refusal too, since it is what a `--database` caller sees.
- **Keep secrets off the command line.** A new value that can carry a credential, such
  as a password or a download URL, comes from a file or stdin, not an argument.
  `--set FIELD=VALUE` remains for plain fields, and its help says so; a plugin's
  credentials go in `--config-file`.
- **Wait as long as the host may take.** The CLI's default is 10 seconds; a command on a
  route that waits on a plugin states a longer `wait` than the host's budget for that call.
  A request working through many items in turn (`upgrade`, a long `blocklist add`) can
  outlast any fixed wait; it then reports that the request may still take effect, and
  `upgrade` takes a longer `--wait`.
- **Exit non-zero when a new command's outcome failed**, even if the host answered with
  a success status, so that `solarr … && next` stops. Print the host's answer anyway.
- **Document it.** Every new command, action and option has `--help` text that states
  any format it expects and where its values come from. Add it to the README's command
  table, and to its section for that area when the command chains with others.

## Measure against production data

Performance work and behavior-unchanged refactors are checked against a
scrubbed snapshot of the deployed database, not only synthetic fixtures: a
synthetic library misses what real history accumulates.

- `SOLARR_SNAPSHOT_HOST=<ssh host> uv run tools/prod_snapshot.py fetch` (you run it:
  it uses your SSH key; set `SOLARR_SNAPSHOT_HOST` to your deployment's SSH host)
  takes an online backup on the deployment, scrubs it locally and stores it under
  `.omc/snapshots/<time>/solarr.db` with `latest` pointing at it. Scrubbing
  empties and disables plugin configurations, masks credentials and download
  URLs, and refuses the file if a removed value survives. Refetch when the
  deployed library has moved on; `scrub PATH` scrubs a database already here.
- `uv run python tools/bench_reads.py [--base REF]` times the hot native and
  compat reads (median, statements, status) over a copy of the snapshot. With
  `--base` it runs the same reads on that revision and flags any body that
  differs, exiting non-zero.
- `uv run python -m benchmarks [--base REF]` times whole user flows (add,
  browse, search, grab, import, edit, remove, compat polling, restart) over a
  seeded synthetic library of `--titles` size, and marks steps that moved
  beyond a threshold. It needs no snapshot, so it covers writes and scale the
  snapshot cannot; see [benchmarks/README.md](../benchmarks/README.md).
- `SOLARR_SNAPSHOT=latest uv run pytest -n0 tests/test_snapshot_reads.py` runs
  the opt-in statement and time budgets; without the variable they skip, so CI
  and pre-push never need the snapshot.

A snapshot is opened only as a copy, since opening it migrates it. It is
household data: keep it under the ignored `.omc/`, never commit it, and report
only counts, timings and digests.

## Test seams

A test states the collaborators it controls through the code's own parameters
rather than replacing module attributes behind it: `create_app(plugins=...)`,
a service's `clock`, a fake plugin instance. A typed parameter is checked by
ty, survives renames and import-style changes, and stays inside the
one object a test built. Production code takes the dependency with its real
default; group related knobs in a small dataclass rather than a long signature.

`monkeypatch` stays right for environment variables (`setenv`), third-party
entry points a CLI test must not start (`uvicorn.Server.run`) and syscall fault
injection in race tests (`os.link`). Do not add a seam only to reach a private
helper; inject time, I/O, concurrency limits and plugins. Command-line scripts
under `tools/` may patch their own commands to test orchestration order, so
their safety checks (such as `dev_env reset`'s ownership guards) stay unbent
for tests. Plugin tests inject `HostPlugins(channel=InProcessPluginChannel())` for fast
contract tests or `ScriptedPluginChannel` for controlled call outcomes. Script
canonical methods (`search`, `add`, `status`, `inspect`) on the channel; do not
replace lifecycle/service methods. Real process conformance exercises isolation,
serialization and deadlines separately. A route or compat test whose subject is
how it maps a service's outcome may stub that service's public method. Say so in
a comment that names the test owning how the real outcome is produced. A race
test may wrap the public read a race happens around when no parameter reaches
that window, and says which write it races with. To fail a transaction part-way,
`refuse_writes` (`tests/conftest.py`) has SQLite refuse one table's writes, so the
test names a table rather than the private method writing it.

## Test contracts, not implementation

A test should fail when behavior breaks and stay green through a refactor. The
November 2026 audit found both failures: 7% of production-facing tests reached
private symbols, and spies that passed with the bug they guarded put back. Hold
new and changed tests, Python and frontend, to these:

- **Observe what a caller can observe:** a public API, a constructor parameter,
  stored state read back, rendered output. Check: renaming a private symbol
  leaves the test green. Reach a private name only for fault injection or a bound
  with no public observable, and say which in a comment.
- **Derive the expected value from the contract.** Read the migration head from
  Alembic and assert a formula's floor, ceiling and direction; a copied constant
  only proves the constant was copied. Pin a literal when the value is itself the
  contract, such as upstream-compatible output.
- **Give a negative test a positive control:** the same counter must see the work
  when it does happen. `from x import f` gives each importer its own binding, so
  a spy on one module misses the rest. Use `calls_of` in `tests/conftest.py`, or
  count at the lowest shared entry (`re._compiler.compile`, `hashlib.scrypt`).
- **Use the real collaborator where it can run.** A stub stays free of production
  logic; one that copies logic tests the copy and drifts from the original.
- **Mark a test that reads documentation** with `pytest.mark.reads_docs`. CI skips
  the other Python tests when only documentation changed.

### Prove a test catches its bug

Do this when a slice adds a seam, rewrites a guard or replaces a removed check
on a data-integrity path: import and file placement, acquisition and queue
state, storage and transactions, deletion, and authentication. Mutate only what
the slice changed, one mutant per guard or rule. Elsewhere, a regression test
that fails on the old code is enough. Green tests alone cannot show that a guard
guards anything.

1. Export the working tree to a scratch copy, so the real tree stays untouched:
   `git ls-files -z --cached --others --exclude-standard | tar --null -T - -cf - | tar -x -C "$COPY"`.
   `git archive` would drop uncommitted work. For Python, set `PYTHONPATH` to the
   copy's `src` and every `packages/*/src`, then confirm `solarr.__file__` is under
   the copy, since the main venv's editable install otherwise tests the real tree.
   For `tools/ui_verify.py`, `git init` and commit in the copy and symlink both
   `node_modules` directories.
2. Run the target unmutated. It must pass, or stop here: a failure from any cause
   reads as a caught mutation, so a broken harness reports a full set of catches.
3. Reintroduce the real bug and run again. It counts as caught only when the
   failure comes from the assertion that owns the contract; read the message
   rather than the exit code.
4. When a mutant survives, check that it changed behavior. An equivalent mutant
   (`w-auto` on a grid item that already stretches) needs a stronger one; a real
   behavior change that survives means the test has a gap to fix.

Done when every mutant is caught at its assertion or shown to be equivalent, and
the result is recorded with the delivery evidence.

## Keep the issues useful

GitHub issues own open work and priority. Each states a short problem/outcome,
acceptance and any real dependency; the kind is a label (`bug`, `ux`,
`feature`, `ops`). Do not keep a second tracker for the same work.

Status is a label: `ready`, `in progress`, `blocked` (with the reason in a
comment) or `later` (with the trigger that should bring it back). Order ready
work by user impact; separate priority from code dependencies. New
observations can be one sentence until triaged. Expand only the slice about to
start; a large spec belongs in a linked `docs/` file, with its status still on
the issue. Close an issue with the pull request or commit that delivers it and
its evidence; Git keeps history.

## Record decisions where they belong

When desired behavior is not obvious from the request or existing Solarr
contracts, use the equivalent Sonarr or Radarr behavior as the default:
Sonarr for TV workflows, Radarr for movie workflows, and the closest applicable
workflow for shared behavior. Verify it against upstream source, official
documentation or an observed version; record the reference with the decision.
If they differ, choose the behavior that fits Solarr's unified model and explain
why. Explicit Solarr requirements and safety boundaries take precedence;
document intentional departures in the owning decision record. This guides
behavior, not mandatory screen-layout imitation, and does not promote deferred
features into the current scope. Compatibility API surfaces retain their stricter
requirement to match their respective upstream contracts exactly.

| Decision | Home |
| --- | --- |
| Product direction, scope or release commitment | PLAN.md, with the reason for the change |
| Interaction, presentation or reusable UX convention | DESIGN.md, with the user problem it resolves |
| Durable model, persistence, API/compatibility, security or module boundary | Next numbered [ADR](adr/README.md) before implementation relies on it |
| Small local implementation choice | Owning code/docs or commit message, with rationale when it is not obvious |

An ADR names the problem, decision, alternatives and consequences. Link the
issue and relevant prior decisions; mark an old ADR superseded when replacing
its contract. A decision has one authoritative home; status reports link to it.

## Keep evidence with the change

A pull request carries its verification: commands run, results, and
screenshots for UI changes. Measurements that outlive one change go in a
report under `docs/`, linked from the issue. Do not append session narratives
to tracked files.

Start with the first [`ready` issue](https://github.com/solarr-app/solarr/issues?q=is%3Aopen+label%3Aready).
