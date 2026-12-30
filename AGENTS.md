# Solarr

Unified TV + movie management — ground-up merge of what Sonarr and Radarr do.
Python, plugin-first, drop-in *arr API compatibility.

Read `PLAN.md` for direction. Open work and priority live in the GitHub
issues (`gh issue list`, `gh issue view N`); follow `docs/development.md` for
issue intake, verification, decisions and closure. Read only the relevant
architecture/ADR/design references for the task.

For a requested feature, bug fix or UX implementation, use the local
[$solarr-feature-slice skill](.agents/skills/solarr-feature-slice/SKILL.md).
It carries one user outcome through implementation, verification and closure.

For UX/UI review findings, audits, dogfood observations or bulk issue intake,
use the local `$review-to-issues` skill at
[SKILL.md](.agents/skills/review-to-issues/SKILL.md). It owns triage, templates
and tracking. Review-only requests end after triage; implement fixes when
the request includes implementation.

For focused browser verification of a UI change, use the local
[$solarr-ui-verify skill](.agents/skills/solarr-ui-verify/SKILL.md). It selects
checks around `tools/ui_verify.py`, which owns isolated fixtures and evidence.

## Current state

Ongoing feature delivery and UI/UX polish over the implemented parser, core,
compatibility surfaces and web UI. Open obligations and release decisions are
issues; a change's evidence belongs in its pull request.

## Monorepo layout (uv workspace)

- `src/solarr/` — the application (FastAPI, core engine). Phase 1+.
- `packages/parser/` — `solarr-parser`, standalone package (distributed from git only). Pure functions,
  zero dependencies, no IO. Its root exports `tv_parser`, `movie_parser` and
  `audiobook_parser`, one per kind of name (ADR-0095, ADR-0097).
- `packages/plugin-api/` — `solarr-plugin-api`, the plugin contract package
  (ADR-0018). Same purity rules as the parser.
- `packages/sdk-python/` — `solarr-sdk-python`, generated from `src/solarr/openapi.json`
  (ADR-0072). Never edited by hand: `uv run python tools/generate_python_sdk.py`.
- `packages/cli/` — `solarr-cli`, the `solarr` command. Talks to a host through the
  native API; the application adds its database commands by entry point.
- `tests/` — app tests; `packages/parser/tests/` — parser tests + corpus fixtures.

## Hard rules

- **Dependency direction: app → parser, never parser → app.** `solarr_parser`
  must never import `solarr` or gain runtime dependencies. It stays consumable
  by projects that know nothing about Solarr.
- **`solarr_cli` and `solarr_sdk` never import the application** or the parser.
  What needs the host's database belongs in `src/solarr/cli.py`.
- **Corpus fixtures are language-neutral** (YAML/JSON in
  `packages/parser/tests/corpus/`) — no Python in fixture files. Other projects
  consume them directly.
- **No `if is_tv:` branches in core engine code.** TV/movie differences live in
  media-type modules behind the interface in `docs/architecture.md` (Media
  model). If a change needs a media-type conditional in core, the interface is
  wrong — stop and redesign.
- **Compat API surfaces (`/sonarr/api/v3`, `/radarr/api/v3`) mirror upstream
  behavior exactly**, including non-RESTful quirks. Cleanliness belongs in the
  native API only.
- Package installs resolve through the configured registry as-is — never add
  `--index-url`/registry flags or edit registry config.

## Commands

Feature work follows `docs/development.md`.

### Local checks

- `uv sync` — install/refresh workspace
- `uv run pytest` — all tests (app + parser); runs across cores via xdist
  (`--dist worksteal`), pass `-n0` for a serial run (`-s`, `--pdb`)
- `uv run ty check` — covers all workspace packages and tests (ADR-0064)
- `uv run ruff check` / `uv run ruff format`
- `tools/git-hooks/install.sh` — point this clone at the versioned git hooks
  (`core.hooksPath`); `pre-push` runs a secret scan of the pushed commits
  (`tools/gitleaks.sh`), format, lint, types and contract checks.
  `tools/git-hooks/pre-push --full` adds tests and builds as in CI. Bypass a
  single push with `SOLARR_SKIP_HOOKS=1 git push`.

## Conventions

- When desired behavior is not obvious, default to parity with the relevant
  Sonarr or Radarr workflow. Verify upstream behavior rather than guessing;
  explicit Solarr requirements take precedence. Follow the
  [decision guidance](docs/development.md#record-decisions-where-they-belong).
- A slice that adds or changes an `/api/v1` route keeps `solarr` in step:
  [CLI rules](docs/development.md#keep-the-cli-in-step-with-the-api)
- A user-facing change adds its own file in `docs/changelog/` (its README has the
  format). Never edit `CHANGELOG.md` outside a release: that conflicts with every
  other open pull request
- Python 3.12+, strict `ty` from the first line — no untyped code lands
- Parser package versioned independently from the app
- Architecture decisions get recorded: significant ones as ADRs (`docs/adr/`);
  smaller ones in the owning document or code/commit rationale, per
  `docs/development.md`
- GPLv3
