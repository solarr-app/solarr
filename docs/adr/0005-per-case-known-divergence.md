# ADR-0005: per-case `KnownDivergence` registry for upstream self-contradictions

- Status: accepted (human decision through the agent loop's review path;
  implemented in the same session)
- Date: 2026-08-17
- Scope: `packages/parser/tests/corpus_map.py` (new `DIVERGENT_CASES`
  registry), `packages/parser/tests/conftest.py` (harness marking),
  `packages/parser/tests/test_corpus.py` (reconciliation); indirectly fixes
  the agent loop's gate misclassification without touching the loop's shared library

## Context

`radarr/extended_quality_parser_regex::should_parse_ultrahd_from_title`
case 006 (`Into the Movie 2016 2160p Netflix WEBRip DD5 1 x264-Whatevs`,
upstream `Quality` id 18 = WebDL2160p) is unsatisfiable:

- `radarr/quality_parser_fixture::should_parse_webrip2160p_quality` and
  `sonarr/quality_parser_fixture::should_parse_webrip2160p_quality` pin the
  same textual pattern (streaming-service tag + literal `WEBRip` token,
  e.g. `2160p Netflix WEBRip`, `2160p AMZN WEBRip`) as **WebRip2160p**.
- This one case pins the identical shape as **WebDL2160p**.

The upstream Radarr suite is internally inconsistent about what
`<service> WEBRip` means. Traced in `_quality.py::_SOURCE_RULES`: the
`WEBRIP` and service-tag `WEBDL` branches are mutually exclusive on the same
regex alternation — any change flipping this case flips the (currently
passing) webrip groups. There is no implementation that satisfies both.

The registry could not express this: `Mapped`/`Deferred`/`OutOfScope` are
keyed per `(project, fixture, group)`. Un-deferring the 7-case group
(commit d6f4068, 6/7 passing) left one permanently failing case, which the
agent loop's `run_gates()` classifies as a regression by construction — a
previously-`Deferred` case is invisible to the failure baseline, so a
documented divergence in a freshly-mapped group always reads as "new
failure". This escalated to a human halt (BLOCKED.md, 2026-08-17).

This is the same structural gap ADR-0002 (assertion strength) and ADR-0004
(registry can't express a different entry point) each closed: the harness
vocabulary was missing a word.

## Decision: per-case `KnownDivergence`, marked `xfail(strict=True)`

`corpus_map.py` gains a second, per-case registry:

```python
DIVERGENT_CASES: dict[tuple[GroupKey, int], KnownDivergence] = {
    (
        ("radarr", "extended_quality_parser_regex", "should_parse_ultrahd_from_title"),
        6,
    ): KnownDivergence("..."),
}
```

The harness (`conftest.py::pytest_generate_tests`) marks a divergent case
`xfail(strict=True, reason=...)` in **both** normal and `--corpus-strict`
modes:

- **xfail, not skip:** the case still executes every run; the assertion is
  not weakened, its outcome is inverted with a documented reason.
- **strict=True:** an unexpected pass fails the suite. Since the divergence
  claim is "this cannot pass without breaking the webrip groups", an XPASS
  means either those groups broke or the divergence analysis was wrong —
  both must surface loudly.
- Because xfailed cases never appear in pytest's `FAILED` list, the agent
  loop's gate's `failing_tests()` no longer misclassifies documented divergences as
  regressions. The loop's shared library stays untouched.

Guardrails:

- Adding an entry requires an ADR documenting the contradiction — the same
  bar as `OutOfScope` changes (ADR-0001). This is not a skip-to-get-green
  channel.
- `test_corpus.py::test_divergent_cases_reference_mapped_cases` reconciles
  the table: every entry must point at a real case index inside a `Mapped`
  group, so re-extraction or remapping forces re-triage.
- The pass-rate meter still counts the case in its category total (not in
  passed) — divergences stay visible in the meter, they just stop tripping
  the regression gate.

## Rejected alternatives

1. **Re-defer the whole 7-case group** (revert the corpus_map hunk of
   d6f4068). Loses 6 verified passing cases to hide 1 documented
   contradiction; the un-defer was intentional documentation work.
2. **Adapter-level carve-out for this title** (special-case the string in
   `_ultrahd_quality_id`). Silently converts a failing assertion into a
   passing one — exactly the "weaken tests to get green" pattern the
   fix-forward rules forbid, and invisible to the accounting.
3. **Exempt documented divergences inside `run_gates()`**
   (in the loop's shared library). Fixes only the gate, not the registry's missing
   vocabulary; requires the gate to parse prose in the status log or a
   side-channel file; and the file is shared with the OpenCode driver.
4. **Edit the fixture.** Fixtures are untouched extraction output
   (ADR-0001); re-extraction would silently resurrect the contradiction.

## Consequences

- `should_parse_ultrahd_from_title` is 6 passing + 1 strict-xfail; the
  category can reach its exit-gate accounting without a permanent red.
- The next `[fixtures]` un-defer item that lands with a candidate
  divergence has a sanctioned shape to express it — the wall BLOCKED.md
  predicted ("expect this exact wall to recur") is removed.
- The Phase 0 divergence write-up gains this case as a **corpus
  self-contradiction** (a third bucket alongside adapter translations and
  parser divergences).
- If upstream ever reconciles its fixtures, re-extraction plus the
  reconciliation test forces this entry to be revisited.
