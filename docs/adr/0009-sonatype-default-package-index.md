# ADR-0009: repository installs use the default package index

- Status: superseded on 2026-10-18 (originally accepted 2026-08-17)
- Date: 2026-10-18
- Scope: repository dependency resolution and developer tooling

## Context

From 2026-08-17 the root `pyproject.toml` named a private PyPI proxy as uv's
default index, and the app image pointed `PIP_INDEX_URL` at it, because direct
PyPI downloads failed in the development environment at the time. The proxy is
no longer reachable, and the project is about to become public. A public
checkout cannot depend on a private host.

## Decision

The repository configures no package index. uv and pip resolve from public
PyPI, and `uv.lock` records PyPI sources. The lock was regenerated with every
package at the same version and file hash as before.

A developer or build host that needs a mirror sets it outside the repository,
in user-level uv/pip configuration or environment variables (`UV_INDEX_URL`,
`PIP_INDEX_URL`), never in committed files.

## Consequences

- A fresh clone installs with `uv sync` and no registry configuration.
- Mirrors are each environment's own concern, and none is committed.
- Publishing `solarr-parser` remains a separate operation.
