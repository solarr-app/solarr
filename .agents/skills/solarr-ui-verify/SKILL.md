---
name: solarr-ui-verify
description: Verify a Solarr UI change with focused browser checks against a fresh synthetic local host. Use for layout, accessibility, keyboard, loading-state or browser regression evidence; select existing checks and report coverage limits.
---

# Solarr UI verify

Use the executable [focused runner](../../../tools/ui_verify.py) for repeatable
setup, fixtures, assertions and cleanup. Read its
[usage and coverage](../../../docs/ui-verification.md) before selecting checks.
This skill chooses verification scope; the runner owns execution mechanics.

## Select and run

1. Read the issue/change acceptance and relevant DESIGN.md rules. Identify the
   claim requiring a real browser. Reuse targeted component tests for behavior
   already owned there; avoid replacing semantic assertions with screenshots.
2. Choose routes and checks from `uv run python tools/ui_verify.py --help`.
   Run the smallest set that proves the claim. Layout covers 390px; keyboard is
   the root-folder journey, not a generic check of every selected page. Use the
   explicit viewport/browser options when their behavior matters. For
   role-gated UI, pass `--role viewer|editor|requester` (default `admin`) so the browser
   signs in as that fixture account; `--check role-access` proves the
   admin-only Settings controls appear for Admin and are absent otherwise.
3. Run the command from the repository root after edits are stable. It builds
   the SPA, starts its own host, seeds synthetic targets and retains evidence.
   Let its failure status stand; diagnose failed prerequisites or assertions
   before rerunning. Preserve the previous failure evidence.
4. Read the manifest, browser JSON and relevant screenshots/trace. Report what
   was exercised, what passed/failed, artifact paths and acceptance still
   unverified. Close an issue only when its actual acceptance passes.

To look over the whole application, or every page a shared component reaches, make a
[screenshot map](../../../docs/ui-verification.md#map-the-whole-application) of a
running host with `tools/ui_map.mjs`.

## Coverage boundaries

The focused runner uses no external providers or download clients. For search,
artwork, acquisition, import/recovery, scale budgets or distribution claims,
follow the existing Docker qualification lane described in the usage guide.
Do not substitute empty provider pages for exercised integration behavior.

For a feature-specific gap, add a durable assertion to the appropriate existing
component test or browser journey within the requested scope. A generic layout
pass does not prove a filter's results or a mutation's persistence. Exploratory
browser work may discover new issues; route those findings through the local
review-to-issues skill when triage is needed.

The existing local staging instance may use real integrations. Use the runner's
fresh host for synthetic writes and failure injection. Work against staging or
production only when that environment and the actions are in the user's scope.

Finish once the selected acceptance is proved or a concrete blocker is recorded;
run broader matrices only for a remaining risk or required release gate. Human
usability and screen-reader acceptance remain separate observations.
