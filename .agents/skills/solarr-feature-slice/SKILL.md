---
name: solarr-feature-slice
description: Deliver a bounded Solarr feature, bug fix or UX improvement from a requested GitHub issue or concrete user request through implementation, verification and issue closure. Use for product implementation; review intake and verification-only requests have separate local skills.
---

# Solarr feature slice

Deliver one independently verifiable user outcome. Follow the repository's
[development workflow](../../../docs/development.md) for decision ownership,
verification gates and evidence. This skill supplies the execution
entrypoint; GitHub issues remain the only live tracker.

## Establish the slice

Read [PLAN.md](../../../PLAN.md) and the requested issue (`gh issue view N`).
A concrete user request can start immediately: reuse a matching issue or open a
short one (`gh issue create`) with observable acceptance and scope. Use the review-to-issues skill for a batch of
findings that needs triage before implementation.

Honor the requested issue; choose the first ready issue only when asked to pick
work. Inspect its current implementation and actual prerequisites. Resolve an
in-scope prerequisite first; record a genuine blocker if it needs a separate
product decision or unavailable evidence. Historical campaign checklists do not
authorize resuming unrelated work.

State the outcome, acceptance and relevant exclusions, then label the issue
`in progress`. For a larger change, link a focused design/implementation note
from the issue instead of expanding it.
For UI work, read relevant [DESIGN.md](../../../DESIGN.md) rules. Record changed
contracts in their authoritative home before implementation depends on them,
using the [decision rules](../../../docs/development.md#record-decisions-where-they-belong).

## Implement and prove the outcome

Trace the feature through its owning layers. Host policy belongs in Python;
media differences belong behind media-module interfaces. Include storage,
native API, generated client and UI changes when the outcome requires them, and
the CLI command under [these rules](../../../docs/development.md#keep-the-cli-in-step-with-the-api)
when a route is added or changed.
Reuse the repository's contract generators and existing verification commands;
find their current invocation in AGENTS.md, tools/ and frontend/package.json.

Use acceptance to select verification: targeted behavioral regressions and
applicable lint/types/contract checks. For browser-dependent claims, use the
[solarr-ui-verify skill](../solarr-ui-verify/SKILL.md); its generic checks do not
prove feature semantics. Check relevant desktop/phone, keyboard and failure
states. Follow the development workflow's limits for behavior changes: one
bounded independent review, a second only for a high-severity finding, and
mutation checks only for a changed guard on a data-integrity path. Fix findings within the slice and rerun affected checks.
Pushes run fast checks. CI runs the full suite in `solarr-app/solarr`.
Release qualification applies when
shipping or invalidating distribution evidence.

## Close or hand off

When acceptance passes, put the delivered outcome, verification and material
limits in the pull request (or the closing comment, with the commit), and close
the issue through it (`Closes #N`). Preserve review finding mappings and durable
decisions.

If acceptance is incomplete, keep the issue open with the concrete remaining
failure or blocker. Human acceptance requires human evidence. Capture unrelated
findings as short new issues without expanding this slice. Finish with the
outcome, evidence and remaining limits; continue to another slice, commit, push
or deploy only when included in the user's authorization.
