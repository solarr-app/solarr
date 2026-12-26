# Versioning and releases

Solarr ships five packages from this repository, each versioned on its own:

| Package | Tag | Example |
| --- | --- | --- |
| `solarr` (the application and its image) | `vX.Y.Z` | `v0.3.1` |
| `solarr-parser` | `parser-vX.Y.Z` | `parser-v0.2.0` |
| `solarr-plugin-api` | `plugin-api-vX.Y.Z` | `plugin-api-v1.0.0` |
| `solarr-cli` | `cli-vX.Y.Z` | `cli-v0.1.0` |
| `solarr-sdk-python` | `sdk-python-vX.Y.Z` | `sdk-python-v0.1.0` |

Pre-releases append `aN`, `bN` or `rcN` to the version (`v0.4.0rc1`).

## Distribution

Solarr is distributed only as source from this repository. A release is a git
tag with a GitHub Release holding its notes; nothing is published to PyPI or to an
image registry. Users build the image
themselves (`docker compose up --build`) or run from a checkout, and other
projects depend on a package through its git URL, for example
`solarr-plugin-api @ git+https://github.com/solarr-app/solarr@plugin-api-v1.0.0#subdirectory=packages/plugin-api`.
Each registry account would be one more place the project could be
compromised, so none is kept.

## Where the version comes from

A git tag is the only place a version is written. The build reads it through
`hatch-vcs` (configured in each `pyproject.toml`) and writes the package's
`_version.py`, which `__version__` imports. Nothing is bumped by hand.

- A tagged commit builds as that version: `0.3.1`.
- A commit after a tag builds as the next development version, with the
  commit it came from: `0.3.2.dev4+g1a2b3c4`. A bug report quoting it names
  the exact source.
- A tree without git metadata (a source archive) builds as `0.0.0`, unless the version is passed in:
  `SETUPTOOLS_SCM_PRETEND_VERSION_FOR_SOLARR=0.3.1` (and `_SOLARR_PARSER`,
  `_SOLARR_PLUGIN_API`, `_SOLARR_CLI`, `_SOLARR_SDK_PYTHON`). The image build reads the
  tags itself, and takes these as build arguments (`--build-arg SOLARR_VERSION=0.3.1`)
  where it has no git metadata, as in a linked worktree.
- The development install picks up a new version when tags change
  (`uv sync`); between tags it keeps the version it was installed with.

A tag matching a package's prefix must be a valid version: a malformed
`v0.3-test` stops every build until it is deleted.

The compatibility APIs report emulated upstream versions to their clients
(`EMULATED_VERSIONS`), independent of Solarr's own. Plugins are checked
against the integer `contract_version` of the plugin API, not its package
version.

Solarr loads plugins written for the current contract version and the one
before it; the older load with a health warning
([ADR-0082](adr/0082-managed-plugins.md)). So when the contract becomes N+1,
`solarr-plugin-api` keeps version N's names working until N+2, and
`CONTRACT_VERSION` in `src/solarr/plugins/registry.py` is the one number to
raise. Compatible additions do not change the version (ADR-0065).

## What each number means

Semantic Versioning. Before 1.0:

- **Minor** (`0.3.0` → `0.4.0`): new features, and any breaking change.
- **Patch** (`0.3.0` → `0.3.1`): fixes only, safe to take without reading
  further.

A change is breaking when an existing installation needs the user to act or
loses something: a removed or renamed setting, CLI option or environment
variable; a native API change a client would notice; a plugin contract
version bump; a database migration that cannot be rolled back by restoring
the previous image with the pre-upgrade backup. Compatibility API surfaces
follow upstream and are not Solarr's to break. Mark breaking commits with
`!` (`feat(api)!: …`) or a `BREAKING CHANGE:` footer, and say so in their
changelog entry.

Upgrades run database migrations forward only. Going back to an older version
means restoring the backup taken before the upgrade
([backup and restore](backup-restore.md)).

## Making an application release

1. Choose the version from the unreleased changes and the rules above.
2. Move the [unreleased entries](changelog/README.md) into the changelog:
   `uv run python tools/release_changelog.py X.Y.Z`. Compare the section with
   `uv run --group release git-cliff --unreleased`, which lists the commits, and add
   what is missing. Then edit it for readers: merge related entries, drop internal
   ones, state breaking changes and what the user must do.
   The tool stops if there are no entries: add them first. A final release after
   pre-releases also covers their changes, so merge their sections into its own;
   with no new entries, rename the last one to `[X.Y.Z] - YYYY-MM-DD` instead.
3. Open a pull request titled `chore(release): vX.Y.Z` with only the changelog
   changes. When the release changes how plugins are installed or loaded, or what the
   image holds, also run the managed plugin checks:
   `docker/plugin-verify/run-verify.sh` (the image, an upgrade and a lost install
   folder) and `uv run python tools/verify_managed_plugins.py` (a checkout on Linux,
   across `uv sync`). Each ends with "managed plugins: OK".
4. Update its branch from `main`, so no change slips in without its entry, and merge it
   once the gates pass. The [release workflow](../.github/workflows/release.yml)
   sees the new version at the top of `CHANGELOG.md`, tags the merged commit `vX.Y.Z`
   and creates the GitHub Release from that section. Do not tag by hand. If the
   workflow fails, fix the cause on `main` and start it from the Actions page ("Run
   workflow"): it tags the commit that released the version, not the fix. If it reports
   unreleased entries in that commit, a change merged without being announced: tag the
   commit by hand if that is acceptable, then run the workflow to create the Release.

Merging is the release: a published tag can be neither moved nor deleted, so check the
version and the section before you merge. Correcting the changelog later releases nothing.

Parser and plugin API releases are tagged by hand with their own prefix
(`git tag -a parser-vX.Y.Z -m "…"`, then push the tag); their changes are described in
the package's README or release notes, not in this changelog.
