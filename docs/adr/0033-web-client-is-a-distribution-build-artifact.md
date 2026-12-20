# ADR-0033: generate the web client while building distributions

- Status: accepted
- Date: 2026-08-24
- Scope: generated frontend output, wheel and Docker builds
- Supersedes: ADR-0030's checked-in static-client mechanism

## Context

The browser client is completely derived from tracked frontend source, the
lockfile and pinned toolchain. Keeping its minified HTML, JavaScript and CSS in
Git duplicates source, produces noisy diffs and adds a manual synchronization
step. Production still must run without Node and receive a client built from the
same revision as the Python host.

## Decision

The whole `src/solarr/web/` tree is ignored and disposable. The application
wheel's Hatch build hook performs a frozen pnpm install, runs the pinned Vite+
frontend build, canonicalizes TanStack's volatile prerender timestamp, validates
the client output, and adds `src/solarr/web/client/**` to the wheel as an
explicit build artifact. Server-side TanStack output remains excluded.

Docker and release flows consume the wheel, so they use the same build path.
The installed application contains the static client but needs only Python at
runtime. A source checkout that has not run a frontend or wheel build may return
404 at `/`; that is an intentional development-state distinction, not a
supported distribution shape.

## Consequences

- Git stores frontend source, catalogs, generated API bindings and lockfiles,
  but no bundled web output.
- Building the application wheel requires the pinned Node/pnpm toolchain
  and package-registry access or a warm pnpm store.
- `uv build --wheel` is the authoritative integration gate: it proves the
  client can be regenerated and included in the Python distribution.
- FastAPI remains the only production process and no Node server bundle ships.

## Rejected alternatives

1. **Continue checking in the client.** This preserves source-checkout serving
   at the cost of duplicated generated files and stale-artifact maintenance.
2. **Build on application startup.** Production would require Node, network or
   a package cache and would make startup mutable and failure-prone.
3. **Ship a separate frontend image.** It would reverse ADR-0030's one-process,
   one-origin deployment decision without a product requirement.
