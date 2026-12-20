# ADR-0039: a format test explains rather than decides, and a bulk edit is one critical section with per-target outcomes

- Status: accepted
- Date: 2026-08-25
- Scope: `solarr.formats`, `solarr.library`, `solarr.readmodel`, `solarr.native`,
  `solarr.api_models`, the native `/api/v1` configuration surface
- Builds on: ADR-0022 (custom format representation and decision policy),
  ADR-0026 (host-owned target facts), ADR-0028 (compat profile and format
  surface), ADR-0030 (OpenAPI is the frontend contract), ADR-0035 (monitoring is
  a value-stating idempotent write)

## Context

Phase 3.4 puts configuration in the browser: root folders, quality definitions
and profiles, custom formats with live release testing, the four provider kinds,
and then bulk monitoring and profile edits over a selection.

Most of that surface already existed. Every configuration route was reachable
and every write already ran through the write coordinator — but the routes
carried no `operation_id` and no `response_model`, so the generated TypeScript
client saw anonymous operations answering open records. Under ADR-0030 that is
the difference between a checked contract and a browser probing `unknown`.

Two things did not exist at all. A person writing a custom format had no way to
find out what it matches short of waiting for a real release to appear on an
indexer. And a person who wanted to stop monitoring forty series had forty
requests to make, with no record of which half of them landed if the tab closed
in the middle.

## Decision

1. **Every configuration route the browser touches names itself.** Root folder
   create/read/delete, the quality definitions read, quality profile CRUD,
   custom format CRUD, the profile assignment pair, the plugin manifest read and
   the five instance operations for each of the four plugin kinds now declare an
   `operation_id` and a `response_model` from `solarr.api_models`. Instance
   operations are named per kind — `addIndexer`, `addDownloadClient` — because a
   generated client reads them as the separate calls they are; one shared name
   for four kinds would collide.
2. **A format test explains; it never decides and never stores.** `POST
   /api/v1/custom-formats/test` runs the same parse and the same arithmetic the
   decision path runs, and reports the outcome instead of acting on it. It
   persists nothing, so a format can be tested before it is saved as easily as
   after.
3. **The explanation is per specification, not per format.** `formats.evaluate`
   returns a `FormatVerdict` carrying each `SpecificationVerdict` — the outcome
   of every individual test, negation already applied. A format that did not
   match is only useful to a reader when it also says which of its own tests
   refused, and the decision path already computes exactly that on its way to a
   yes or no. `CustomFormat.matches` and `format_score` are now projections of
   that one evaluation, so the tester cannot drift from the decision.
4. **A disabled format is explained, and still not scored.** Scoring skips it;
   explaining it does not. "This format matches but is switched off" is the
   answer a person needs when a release they expected to score did not, and
   reporting it as "did not match" would send them to edit a working pattern.
5. **A score of zero and an unscored release are different answers.** The tester
   takes an optional profile. With one, every format reports its contribution
   under that profile — including `0` for a matched format the profile does not
   score — and the response carries the total. Without one, every score is
   `null`, because nothing scored anything. A tester that printed `0` for both
   would be lying about one of them.
6. **A title the parser cannot read is refused, not answered.** An unparseable
   string comes back `422`. Reporting eight formats that "did not match"
   something that was never parsed would blame the formats for the input.
7. **A bulk edit is one critical section, not one transaction.**
   `BulkTargetEditService.apply` runs the whole selection inside a single
   `WriteCoordinator.run`, so no other writer interleaves with it. It is
   deliberately not atomic across targets: a target the host does not own cannot
   be edited, and refusing the other thirty-nine because one link was stale is a
   worse answer than applying them and saying which one failed. Every target is
   reported, applied or not, with the host's own reason.
8. **A bulk edit states values, exactly as a single edit does.** Omitting
   `monitored` edits only the profile; omitting `profile` leaves every
   assignment alone. Sending `profile` as null clears the assignments so those
   targets inherit the default again — "use the default" is a different act from
   "leave it alone", and the two absences are distinguished by whether the field
   was sent. A body that states no change at all, an empty selection, and a
   selection naming a target twice are all refused rather than answered with a
   list of targets nothing happened to.
9. **Existence is asked of the read model.** `LibraryReadModel.owned` answers the
   kind-blind question "does any media module own this target" without building
   the joined detail document. The bulk service receives it as a predicate, so
   `library.py` still reads no media kind and does not import the read model.

## Consequences

- The native surface gains `testCustomFormats` and `bulkEditTargets`, and 40
  existing configuration operations gain names and response schemas. The
  generated client can now express the whole of 3.4 without a single anonymous
  operation.
- `formats.evaluate` is the one matching path. A future specification kind is
  implemented once and is explained by the tester for free.
- Bulk edits publish the same `TargetMonitoringChanged` events single edits do,
  one per target, so the change feed and the browser's cache invalidation need
  no bulk-specific handling.
- Not decided here: bulk removal, bulk root-folder moves and bulk tag edits.
  Nothing in 3.4's journeys asks for them, and a destructive bulk operation
  deserves its own decision about what a partial failure means.
- Not decided here: editing a quality definition. The registry is fixed and the
  per-surface size limits stay compat-local (ADR-0028 Decision 2), so the native
  surface reads definitions and does not write them. The browser shows them for
  what they are — the vocabulary profiles are built from — rather than offering
  an edit the host would have to refuse.
