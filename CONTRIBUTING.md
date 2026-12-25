# Contributing to Solarr

Thanks for helping. Bug reports, reproductions from real libraries, fixes and
features are all welcome. Everyone taking part follows the
[code of conduct](CODE_OF_CONDUCT.md). Security problems go through
[SECURITY.md](SECURITY.md), not the issue tracker.

## Before you start

- **Bugs:** open an issue with the Solarr version (System → Status), how it is
  deployed, what you did, what you expected and what happened. Logs and
  release names help; remove API keys and private URLs first.
- **Features and larger changes:** open an issue first and describe the user
  problem. Solarr follows the established *arr workflows where behaviour is not
  obvious, so say how Sonarr or Radarr handle it if you know. Agreeing on the
  outcome before the code saves rework.
- **Small fixes** (typos, an obvious bug with a test) can go straight to a pull
  request.

[PLAN.md](PLAN.md) describes the product direction,
[docs/architecture.md](docs/architecture.md) the module boundaries and
[docs/adr](docs/adr/README.md) the decisions behind them.

## Set up

You need Python 3.12+, [uv](https://docs.astral.sh/uv/), Node.js (the version
in `.node-version`) and pnpm.

```bash
uv sync                      # Python workspace: app, parser, plugin API
pnpm install                 # frontend
tools/git-hooks/install.sh   # run the full checks before every push
```

`python tools/dev_env.py up` starts a local lab with real download clients,
Prowlarr and sample media ([docker/dev/README.md](docker/dev/README.md)); the
[frontend guide](frontend/README.md) covers the web client.

## AI-assisted contributions

Solarr itself is built mostly with AI coding agents (see
[How Solarr is built](README.md#how-solarr-is-built)), so contributions made
with them are welcome. [AGENTS.md](AGENTS.md) and the skills in
`.agents/skills/` give an agent the project's rules and workflow. The bar is
the same as for hand-written code: you understand the change, it is scoped to
one outcome, its tests fail without it, and the verification you describe in
the pull request was actually run.

## Make the change

- Keep a pull request to one outcome, with tests that fail without it.
- Python is fully typed (`uv run ty check`) and formatted with
  ruff. UI changes follow [DESIGN.md](DESIGN.md) and are checked at desktop and
  phone widths and with the keyboard.
- A few rules hold the architecture together:
  - `solarr-parser` and `solarr-plugin-api` never import the application or
    gain runtime dependencies.
  - `solarr-cli` and `solarr-sdk-python` never import the application either.
  - Core engine code has no TV-versus-movie branches; media differences live
    behind the media-type modules.
  - The compatibility APIs (`/sonarr/api/v3`, `/radarr/api/v3`) mirror
    upstream behaviour exactly, quirks included. Clean design belongs in the
    native API.
  - A durable model, API, security or module-boundary decision gets an ADR.

[docs/development.md](docs/development.md) has the full workflow.

## Check it

The [pre-push hook](tools/git-hooks/README.md) scans outgoing commits and
runs static and contract checks. Run the full CI suite locally with

```bash
tools/git-hooks/pre-push --full
```

Or individually: `uv run ruff format --check .`, `uv run ruff check .`,
`uv run ty check`, `uv run pytest`, and the frontend checks in the
frontend guide.

## Commit messages

Use [Conventional Commits](https://www.conventionalcommits.org/): `feat:`,
`fix:`, `perf:`, `docs:`, `test:`, `refactor:`, `build:`, `chore:`, with an
optional scope (`fix(ui): …`). Mark a breaking change with
`!` (`feat(api)!: …`) and say in the body what users must do;
[docs/releasing.md](docs/releasing.md) defines what counts as breaking.

Describe a user-facing change in its own file in
[docs/changelog](docs/changelog/README.md), not in `CHANGELOG.md`: that way pull
requests do not conflict with each other.

In the pull request, describe the outcome and how you verified it: commands
run, and screenshots for UI changes.

## License

Solarr is licensed under GPL-3.0-or-later. By contributing, you agree that your
contribution is licensed under the same terms.
