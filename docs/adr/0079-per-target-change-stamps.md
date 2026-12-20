# ADR-0079: Per-target change stamps for held reads

Status: accepted (2026-11-29).
Problem: list reads at scale.
Builds on: ADR-0016 (SQLite library adapters), ADR-0076 (one transaction per
host write).

## Problem

Whole-library reads are held between writes and dropped when a trigger-kept
counter in `catalog_generation` moves: each owner's
catalog records, every target's details, every item monitoring flag and every
item file. A counter says only *that* its tables changed. So one added title
made the next list read rebuild every record of both owners, and one title
monitoring change re-read every target's details. On a 10,000-title library
that was 946 ms and 392 ms for the next Library read, against a 500 ms target.

## Decision

1. **Triggers stamp the target a row is about.** Migration 0051 adds
   `target_revisions (owner, target_key, revision)` and counter 6. Every
   insert, update and delete on the eleven catalog tables, `item_files`,
   `target_details` and `item_monitoring` moves counter 6 and upserts the
   row's target with the new value. An update stamps the old and the new
   target, since a row can move. Child rows find their target through
   `target_id` or `item_id`; the children a cascade deletes find none, and the
   target's own row stamps it. Stamps are never deleted and never
   backfilled: a reader with nothing held reads everything.
2. **A held read patches only the stamped targets.** Each held read keeps,
   per target, its value and its first row id, plus counter 6 as of the read.
   When its own counter moves it asks for the targets stamped since, in the
   same snapshot as the counters, drops them, reads them again, and sorts the
   targets by first row id: the order a whole read gives. Facts are read in
   chunks of 500 targets; an owner's records in one `IN` of their keys, at
   most 1,000, well inside SQLite's variable limit.
   The answer therefore equals a fresh whole read, which the tests compare
   directly. `HeldByTarget` (`storage/generation.py`) does this for details,
   flags and files; `LibraryStore._held_records` does it for each owner's
   records. Records whose owner had no target stamped are kept as they are,
   and an owner's module is reused while its records are the ones it was
   built from, so a write about one owner rebuilds only that owner's
   module.
3. **Past 1,000 changed targets the read is whole again.** A bulk import or
   a migration that touches most targets reads one query per table, cheaper
   than chunks of keys. So is a database whose counter 6 is behind the held
   revision: a copy restored under a running host cannot say what changed.
4. **Nothing read inside an uncommitted host write is kept**, as before: a
   rolled-back write can leave a counter where it moved it.
5. **A table rebuilt by a later migration must get its triggers back.**
   `test_every_watched_table_keeps_its_stamping_triggers` lists the watched
   tables itself, so a batch-mode rebuild that drops them fails it.

## Consequences

- Library after a catalog write drops to 225 ms and after a title flag
  write to 144 ms on the 10k seed; responses equal the old ones, the run's
  own `added` timestamps aside.
- Every row written to a watched table costs, in the same transaction, one
  more counter update and one upsert (two for an update), each child row's
  with a lookup of its target. Replacing a series with hundreds of episodes
  runs that many more statements inside SQLite; the 1,000-title flow
  benchmark shows no slower step.
- The changed owner's media module is still rebuilt whole from the patched
  records; only the reads below it got incremental.
- Statement-count tests of list reads warm the held reads
  first, since a whole read and a patched one cost different fixed counts;
  `test_target_revisions` bounds both. No media-module interface changed and
  core gains no media-type branch.
- `target_revisions` grows by one row per target ever stamped, removed ones
  included. At household scale that is a few thousand small rows.

## Rejected alternatives

- **Serve lists from indexed SQL with `LIMIT`, a summary table and FTS5**.
  It also fixes the first read after start, but it moves filtering, sorting
  and every derived column out of the media modules into SQL and a second
  write path. Stamps meet the acceptance with no change to how a list is
  answered; R02 stays the direction if the first read must also drop.
- **Hold changes in process memory.** The CLI writes the same database from
  its own process, so only the database knows every write.
- **A row-level revision column on each table.** Every reader would have to
  scan fourteen tables for moved rows and map each back to its target; one
  per-target table answers that with one indexed query.
