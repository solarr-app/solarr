# ADR-0043: Host-owned notifier event subscriptions

Status: accepted (2026-09-25).

## Problem

Configured notifiers receive every broadcast. Their plugin configuration holds
transport settings and credentials, so event selection needs host-owned storage.
The host currently emits only `download.imported` through
`compat/import_events.py`; this includes first imports and upgrades. Domain
change-feed events are not automatically outbound notifications.

## Decision

Add nullable `notification_events_json` to plugin instances (migration 0019).
NULL means every supported broadcast, preserving all existing instances. An
explicit JSON empty list means none; a nonempty list contains unique supported
identifiers. Initially the only identifier is `download.imported`. New IDs
require an explicit future contract extension; reject unknown IDs before
activation or persistence. This creates no new outbound event or transport.

Expose `notification_events` on the native instance model. On creation, omission
or null means all events. On update omission preserves the stored selection;
explicit null restores all, and an explicit list replaces it. Non-notifier
instances reject explicit lists. Responses expose selection separately from
redacted transport configuration. The editor provides an all-events choice and
individual event checkboxes, and explains that an empty selection sends none.

Host broadcast dispatch checks selection before invoking adapters, alongside
existing enablement/capability rules. Direct internal `send` remains a deliberate
single-instance delivery primitive. Queued broadcasts use the selection current
when delivery begins. Subscriptions are best effort; no retries or guaranteed
delivery are introduced. Connectivity tests continue to probe the transport.

No Sonarr/Radarr notification configuration API or payload semantics change.
Selection never enters plugin configuration or changes plugin schema versions.
Existing secret redaction and retained-secret destination checks (ADR-0041)
continue to apply; a selection-only edit retains credentials explicitly through
the existing API mechanism.

## Alternatives and consequences

Storing the selection inside plugin configuration would require every plugin to
understand host policy. A separate subscription framework is unnecessary for
one per-instance selection. A nullable column preserves old broadcasts without
inventing assignments or rewriting credentials. All-events selection also
includes future supported events; explicit lists remain fixed.

## Executable acceptance

- Upgrade a copied schema-0018 database: identities, configuration, credentials,
  enablement and provenance survive; selection defaults to NULL.
- Fake notifier dispatch: all and selected instances receive an import exactly
  once; empty and disabled instances receive zero calls; failures stay isolated.
- Replace selections and reopen the database/service: the next broadcast uses
  the persisted choice. Reject unknown identifiers and non-notifier lists.
- Native create/read/update: distinguish omission, null and empty; reject invalid
  writes without changing stored configuration; preserve masked/retained secrets.
- Desktop/phone and keyboard editor checks cover all/selected/none, saved
  readback, errors, and unchanged secret retention behavior.
