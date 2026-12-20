---
name: review-to-issues
description: Turn Solarr UX/UI review findings, audits, dogfood observations or batches of reported problems into prioritized GitHub issues with traceable evidence and acceptance criteria. Use for review intake, triage and tracking; implement fixes only when requested.
---

# Review to issues

This skill is local to the Solarr repository. Keep evidence in one review
issue and live status on the issues it produces. For triage-only requests,
finish after the review issue and its issues exist. If fixes are also requested, continue through
the existing development workflow for the selected scope.

## Read what the task needs

Read the supplied findings, the open issues (`gh issue list`), and relevant
[DESIGN.md](../../../DESIGN.md) sections. Use
[PLAN.md](../../../PLAN.md) for priority tradeoffs and
[development.md](../../../docs/development.md) for delivery and decision rules.
Inspect current code/UI to check claims where useful; label unverified concerns
as investigations rather than asserting defects.

When writing the review issue and issues, use [templates](references/templates.md).

## Triage

1. Capture the reviewed revision/release, journeys, viewports and input methods
   in one review issue labelled `review`. Give observations review-local IDs
   such as R01. Preserve supplied evidence
   and distinguish reproduced behavior, reported friction and proposals.
2. Compare findings with existing issues and current behavior. Link duplicates
   to their issue; record already-fixed findings with evidence. An unverified
   concern gets a concrete reproduction goal before committing to a repair.
3. Group observations by independently verifiable user outcome. Unclear failure
   text and a hidden retry action may be one recovery issue; acquisition policy
   changes may need a separate host slice. Split large redesigns into bounded
   slices rather than one issue per screenshot or one issue for the whole audit.
4. Open one issue per outcome, labelled by kind (`ux`, `bug`, `feature`,
   `ops`). Link each issue to its review finding and map every finding in the
   review issue to issue numbers or a reasoned disposition: duplicate, already
   fixed or out of scope.
5. Rank by data/recovery risk, user impact and frequency, then dependencies and
   effort, following PLAN.md. Separate priority from technical prerequisites;
   explain meaningful changes to the existing order. Each actionable entry
   names the problem, observable acceptance, real dependencies and verification.
6. Label selected work `ready` and deferred observations `later`, with the
   revisit trigger in the issue. Status is the label, never repeated in text.

Intake is complete when every finding has a traceable disposition, selected
issues have acceptance and priority, and genuine blockers are explicit. Report
created/reused issue numbers, the review issue, priority changes and the next
proposed slice. Draft the issues for approval before creating them unless the
request says to create them; a triage request does not authorize product fixes.

## Deliver and close when requested

1. Label the selected issue `in progress` and follow the
   [development workflow](../../../docs/development.md#work-on-an-issue).
   Put reusable UX decisions in DESIGN.md and consequential contracts in ADRs;
   link them from the issue. Acceptance includes relevant desktop/phone,
   keyboard and failure/empty-state checks.
2. Once acceptance passes, close the issue through its pull request, which
   records the change, checks and limitations. Preserve the review issue's
   findings and mappings; it holds history, not a second live status board.
3. Keep failed verification open with its remaining failure. If a closed problem
   recurs, reopen its issue with the new reproduction;
   unrelated findings receive new IDs. Human acceptance remains open until its
   evidence is recorded.

Before finishing, check finding coverage, one status label per issue and
relative links. Summarize delivered
outcomes and remaining issues without copying the report into the response.
