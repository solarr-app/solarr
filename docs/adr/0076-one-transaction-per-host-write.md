# ADR-0076: One transaction per host write

Status: accepted (2026-11-26).
Review: R01 of the 2026-11-26
architecture review found that a host write spanning several stores was not
one transaction.
Builds on: ADR-0016 (SQLite record adapters), ADR-0052 (recoverable file
organization).

## Problem

`WriteCoordinator.run` serialized host writes with a process-wide lock, but each
store opened and committed its own session. A composite write was serialized
but not atomic: a failure between two commits kept the first. An import is one
case. An import recorded its file rows, then the acquisition update failed
under a lock timeout. The retry took the import as done: it announced nothing
and left the superseded file on disk untracked.

## Decision

1. **The coordinator owns the transaction.** `run` opens a write scope for the
   calling thread (`solarr.transaction`). Every `store_session` inside it binds
   to the scope's one connection per database, so the whole operation commits
   when `run` returns and rolls back when it raises. A nested `run` joins the
   outer one.
2. **Each store call is a SAVEPOINT.** A store call that fails undoes only its
   own statements, as it did with its own transaction, so a caller that catches
   a refusal and continues keeps its earlier writes.
3. **The write lock at the first write.** Until a scope's first DML
   on a database, its store calls join the scope's connection without a
   SAVEPOINT, under pysqlite's lazy transaction control. Reads see the latest
   commit and hold no lock. The first INSERT, UPDATE or DELETE opens a deferred
   transaction with no read snapshot behind it, so it waits `busy_timeout` for
   the write lock and does not fail with `SQLITE_BUSY_SNAPSHOT`. From then on
   each store call is a SAVEPOINT as in 2. If the first writing call fails,
   rolling back the whole transaction undoes only its own statements, since
   nothing earlier was written, and one closed uncommitted rolls back too. A
   store call nested inside such a call takes the write lock (`BEGIN
   IMMEDIATE`) and joins as a SAVEPOINT, since its own rollback would end the
   outer call's transaction; the outer call's earlier reads held no snapshot.
   The lock then lasts to the run's next checkpoint or end, written or not. A
   write is marked when SQLite opens the transaction, at the statement. Only
   statements that start with INSERT, UPDATE, DELETE or REPLACE begin it, so a
   `WITH`-prefixed write or DDL before the first write would commit alone;
   none exists outside migrations. The scope trusts SQLite's own transaction flag
   rather than SQLAlchemy's. If SQLite ended the transaction under it
   (`SQLITE_FULL`), every later store call and the commit raise
   `LostTransactionError`, so no later SAVEPOINT commits alone.
   *Superseded:* the scope first issued `BEGIN IMMEDIATE` at its first store
   session, read or write, which held outside writers behind read-mostly runs.
4. **Durable before irreversible.** `commit_pending()` runs at the top of every
   helper that places, links, renames or unlinks a library file. Database state
   that precedes a filesystem effect is durable before it, as when each store
   committed alone, and no transaction is open across a slow copy. ADR-0052's
   journal ordering is unchanged. Atomicity holds for the writes between two
   effects: for an import, the file records and the acquisition update.
5. **Events after commit.** `EventBus.publish` inside a scope is delivered when
   the scope commits (at a checkpoint or at the end) and dropped on rollback.
   A subscriber on another thread therefore reads the state the event names.
   Callbacks run outside the scope, so a subscriber's reads do not reopen the
   write lock before the effect a checkpoint precedes.
6. **No cache keeps an uncommitted read.** A read inside a scope that holds
   uncommitted writes sees them (`read_snapshot` joins the scope), and
   generation-keyed caches do not keep its value: a rollback can reuse the
   change count it was read at.
7. **Some steps commit on their own.** Plugin lifecycle saves and removals
   commit before their in-memory and plugin-channel effects. An organization
   repath commits before its source cleanup. Each target of a bulk edit
   commits before the next, so an outcome reported as applied stays applied.

## Consequences

- The earlier ordering trick is unnecessary. A failed password change leaves both
  the hash and the sessions as they were.
- A write that runs inside `run` holds SQLite's write lock from its first write
  to its end or next checkpoint. A CLI process writing to a live host's
  database waits up to `busy_timeout` for it. Slow work (plugin calls, copies)
  must stay outside `run` or after a checkpoint, as it already had to stay
  outside the coordinator lock.
- Reads before a run's first write are not one snapshot: each store call sees
  the latest commit, as before this decision. A run that needs a consistent
  read across calls uses `read_snapshot`. A store call that reads and then
  writes may see a commit by an outside writer land between the two, as when
  each store committed alone; in-process writers still queue on the
  coordinator's lock.
- A crash after a file is placed but before its records commit still leaves the
  new bytes under the old record. Fixing that needs an import journal like
  ADR-0052's, which is outside this decision.

## Rejected alternatives

- **`rollback_only` joining (SQLAlchemy's default for a joined session).** A
  store refusal raised inside `session.begin()`, such as a `LookupError` a
  caller handles, would roll back the whole operation silently.
- **An import journal only (the other option).** It fixes one composite
  write and leaves every other write non-atomic.
- **A Unit of Work object passed to every store.** It would change 164 call
  sites and every store signature for the same result as an ambient scope that
  the coordinator already delimits.
