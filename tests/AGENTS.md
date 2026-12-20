# Application test ownership

Read the repository `AGENTS.md` first. These rules come from the September 2026
test audit and preservation review. When writing or changing a test, also follow
[test seams](../docs/development.md#test-seams) and
[test contracts](../docs/development.md#test-contracts-not-implementation); when
removing or replacing a guard, run its
[mutation procedure](../docs/development.md#prove-a-test-catches-its-bug).

- Give each contract a primary owner. Before adding a second execution, name the
  distinct transport, lifecycle, storage, or adapter failure it detects.
- Recorded compatibility replay owns captured response values. Keep focused
  tests for uncaptured requests and tolerated fields. A POST response does not
  prove persistence; assert a subsequent read when storage is the contract.
- Target-removal cleanup and isolation belong in `test_target_removal.py`, through
  the direct store, API and CLI for each media type. A later service cleanup can
  mask a missing transactional store cleanup. Include profile assignments, files,
  metadata, projections, and the surviving target.
- Joined queue/history identity and orphan rows belong in the paged readmodel
  scenario. Preserve focused policy and constructor tests for distinct failures.
- Generic plugin lifecycle checks may share a registry owner. Adapter-specific
  limits, response grammars, authentication denial, and missing-field errors
  still need proof that reaches that adapter or validation branch.
- Assert the actual effect: changed monitoring, bytes delivered to the caller,
  and the credential configured by the fixture. A later guard or an unchanged
  initial value must not satisfy a negative test.
- Consolidate assertions on an existing scenario before removing its duplicate.
  Do not concatenate unrelated executions just to reduce collected cases.
- A missing recorded directory and an absent path field are different branches.
  Preserve both. Lifecycle timestamps need insert and update transitions, and
  concurrency tests need observable overlap plus delivery assertions.

For serial per-test coverage, pass both `-n0` and `--dist=no`; otherwise the
repository's default distribution mode can select a coverage controller without
workers and lose per-test attribution. Compare identical source denominators
and tool settings. Coverage counts supplement contract and mutation review.
