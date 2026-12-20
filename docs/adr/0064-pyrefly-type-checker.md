# ADR-0064: pyrefly strict is the Python type checker

Status: amended (2026-12-17, user decision: switched to ty 1.5+). Originally accepted
2026-10-17; amends the "strict basedpyright" baseline check of
[ADR-0014](0014-local-gates-and-sliced-phase-1.md).

## Problem

Strict basedpyright has been the only Python type gate since Phase 0. It
accepted a real defect: `AcquisitionService` defines a `list` method, so
`list[...]` in later annotations of the class body named that method, not the
builtin (fixed in `995fd38`). Postponed annotations hid it at runtime; any code
evaluating the hints would fail. pyrefly reported it. A full basedpyright run
also takes about 15 s, which slows the pre-push hook and editor feedback.

## Decision

pyrefly (1.x, from the project index) replaces basedpyright as the only
Python type checker. `uv run pyrefly check` is the pre-push gate. The
configuration in `pyproject.toml` under `[tool.pyrefly]`:

- uses `preset = "strict"`, which reports implicit `Any`, missing `@override`
  and unused `# pyrefly: ignore` comments as errors;
- checks the same paths basedpyright did. Its search paths match how pytest
  resolves imports: the repository root, `tests`, both package `src`
  directories and `packages/parser/tests`;
- turns on, as errors, every check basedpyright strict enforced that has a
  pyrefly equivalent the preset leaves off or at warning. Each one names its
  basedpyright rule. Stale `# type: ignore` and `# pyrefly: ignore` comments
  also fail.

Suppressions are `# pyrefly: ignore[<code>] -- <reason>`, the same shape as
the repository's `noqa` comments. The only ones left are tests that misuse an
API on purpose to assert its runtime refusal (frozen-field assignment, a
missing required argument).

Two scoped relaxations, each with its reason in `pyproject.toml`:

- `unknown-argument-type` and `unknown-variable-type` stay off under `tests/`
  and `packages/*/tests/`. pyrefly reports every value *derived* from an
  explicit `Any` as unknown, including every subscript of an httpx
  `Response.json()` payload. basedpyright treated those values as `Any`, and
  even so about 40 test files carried file-level
  `reportUnknownMemberType=false` pragmas for the same payloads. Shipped code
  (`src`, `packages/*/src`, `tools`) keeps both checks on.
- `implicit-reexport` stays off under the Alembic migrations, because
  `from alembic import op` is Alembic's documented idiom. Alembic exports `op`
  with `from . import op`, which pyrefly does not treat as a re-export.

## Alternatives

- **Keep basedpyright and add pyrefly as a second gate.** Rejected: two
  checkers disagree on narrowing. basedpyright narrows a declared outer-join
  row to its non-null assigned type, and the code would need to satisfy both.
- **ty.** Also reports the `list` shadowing, but it is still pre-1.0.
  pyrefly is a stable 1.x release.

## Consequences

- A full check takes under a second, and the same engine serves the editor
  through pyrefly's language server.
- basedpyright strict checks that pyrefly 1.3.2 cannot express are no longer
  type-checked. Where Ruff covers one, the rule is listed:

  | basedpyright rule | Status after the switch |
  | --- | --- |
  | `reportUnusedImport`, `reportUnusedVariable` | Ruff `F401`, `F841` (default rules) |
  | `reportDuplicateImport`, `reportWildcardImportFromLibrary` | Ruff `F811`, `F403` (default rules) |
  | `reportUnusedExpression` | Ruff `B018` (selected) |
  | `reportPrivateUsage` | not checked; Ruff `SLF001` would cover attribute access but is not selected |
  | `reportSelfClsParameterName` | not checked; Ruff `N804`/`N805` are not selected |
  | `reportInvalidStringEscapeSequence` | not checked by a gate; Ruff `W605` is not selected (CPython warns at compile time) |
  | `reportUnnecessaryIsInstance`, `reportUnnecessaryContains` | not checked |
  | `reportUnnecessaryComparison` | partly covered: pyrefly flags `is` comparisons and `==` between disjoint built-ins only |
  | `reportUnusedClass`, `reportUnusedFunction` (unused private symbols) | not checked |
  | `reportUnknownMemberType` (reads) | partly covered: pyrefly 1.3.2 has `unknown-attribute-type` for declarations, not `unknown-attribute-access` |
  | `reportUnknownParameterType` (inferred unknown returns) | partly covered: implicit-`Any` parameters are reported; pyrefly 1.3.2 has no `unknown-return-type` |
  | `reportUntypedBaseClass`, `reportUntypedNamedTuple`, `reportUnusedExcept` | not checked; the pyrefly kinds (`unknown-base-class`, `untyped-namedtuple`, `unreachable-except-clause`) postdate 1.3.2 |
  | `reportConstantRedefinition`, `reportInconsistentConstructor`, `reportTypeCommentUsage` | not checked |
  | `reportInvalidStubStatement`, `reportIncompleteStub` | not checked; the repository ships no `.pyi` stubs |

- When pyrefly gains one of the missing kinds, turn it on under
  `[tool.pyrefly.errors]` and fix what it reports.
- `types-pyyaml` is now a dev dependency, because basedpyright bundled
  typeshed's third-party stubs and pyrefly does not.
- The retired Ralph scripts (ADR-0013) still name basedpyright and are left
  as they were.

## Amendment (2026-12-17): switch from pyrefly to ty 1.5

`ty` reached a stable 1.5 release, removing the pre-1.0 objection above.
`uv run ty check` replaces `uv run pyrefly check` as the only Python type
checker and pre-push gate, consolidating on Astral's toolchain (`uv`, `ruff`,
`ty`) and cutting full-repo check time roughly in half (~0.35 s vs ~0.73 s).

Configuration lives under `[tool.ty.*]` in `pyproject.toml`, covering the same
`include` paths and `extra-paths` with `respect-ignore-files = false` and
strict rule promotions (`deprecated`, `missing-override-decorator`,
`non-exhaustive-match`, `redundant-cast`, `redundant-condition`,
`unused-coroutine`, `unused-ignore-comment`, `unused-type-ignore-comment`,
`possibly-missing-attribute`, `possibly-missing-import`,
`possibly-unresolved-reference`, `unknown-rule-in-ignore-comment` all as
errors). Inline suppressions use `# ty: ignore[<code>] -- <reason>`.
