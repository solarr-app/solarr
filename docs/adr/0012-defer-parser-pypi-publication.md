# ADR-0012: defer parser publication until distribution is useful

- Status: accepted (user decision)
- Date: 2026-08-18
- Scope: Phase 0 exit gate and `solarr-parser` distribution; amends PLAN.md
  Principles 4 and 7 and Phase 0 exit criteria

## Context

PLAN.md originally required a published parser package before Phase 1 could
start. That requirement combined three different properties:

1. the parser is independently packaged;
2. the application consumes only its public interface; and
3. the package is uploaded to public PyPI.

The first two are architectural properties. Public upload is a distribution
operation: it requires a maintainer account and credentials, reserves a public
release, and creates an external compatibility expectation. It does not prove
anything about the parser/application seam that building and clean-installing
the wheel plus exercising a real consumer cannot prove more directly.

There is currently no external consumer waiting for a registry release, and
the project will not be announced publicly until after Phase 1 dogfooding.
ADR-0011's target-scoped context is also intentionally meant to be exercised
by the first application consumer. Making PyPI publication the prerequisite
for that exercise would freeze the least-proven part of the parser interface
before its first real use.

The uv workspace already gives the application a deliberate local dependency
on `solarr-parser`. That is sufficient for development but must not be allowed
to hide packaging errors or private parser imports.

## Decision

Public PyPI publication is deferred. It is no longer a Phase 0 exit criterion
or a prerequisite for beginning Phase 1.

Phase 0 instead proves parser independence with a buildable, clean-installable
wheel. The release check runs an isolated public-import smoke test against that
wheel and invokes a neutral parse without access to workspace source. The
target-aware media-module consumer remains the first Phase 1 tracer bullet.
Workspace source resolution is the normal development path.

The first Phase 1 work is the parser-consumer tracer bullet required by
ADR-0011. It exercises neutral discovery and target-scoped movie,
season/episode, absolute-numbered, and path interpretations without core
media-kind branches. This is product development, not a publishing ceremony.

Publication is reconsidered after that tracer bullet and again before public
project announcement, or sooner if a real external consumer needs a registry
artifact. Reconsideration does not imply automatic publication: a maintainer
must explicitly choose the version and perform the credentialed upload.

Until that decision:

- the parser remains independently versioned and buildable;
- the application depends on it through the uv workspace;
- no publication credentials are stored or used by repository automation; and
- `0.1.0.dev0` remains appropriate while ADR-0011 is implemented and consumed.

## Rejected alternatives

1. **Keep publication as a strict phase gate.** It adds operational friction
   without validating the parser-consumer seam and encourages publishing an
   unconsumed interface.
2. **Stop building an independent parser artifact.** This would make the
   dependency-direction rule aspirational and allow workspace behavior to hide
   packaging mistakes.
3. **Publish automatically after tests pass.** Publication is an external,
   credentialed action and package tests cannot decide whether distribution is
   wanted.
4. **Wait until the entire application is complete.** That would erase the
   parser's independent-product intent. The decision has explicit earlier
   reconsideration triggers.

## Consequences and acceptance gates

- Phase 1 can begin without a PyPI account, token, or public package release.
- Phase 0 no longer promises a publicly released artifact; it promises an
  independently verifiable one.
- Parser packaging remains release-grade: wheel build, metadata inspection,
  clean installation, public-import smoke test, corpus, Ruff, and strict
  basedpyright must remain green.
- The Phase 1 public-interface consumer prevents application code from
  depending on parser implementation modules even though both packages share
  a repository.
- External adoption and feedback arrive later. This is accepted while the
  interface is still being exercised by its first consumer.
- ADR-0011 still governs what must be implemented before any stable parser
  release; this ADR changes when publication happens, not the release contract.
