# ADR-0045: Opt-in managed library file deletion

Status: accepted (2026-09-25).
Amended by [ADR-0088](0088-background-library-removal.md): a title's files are deleted
one host write at a time before its records go, and the Library page removes in the background.

## Problem

Removing a library target or item file currently forgets Solarr records while
leaving media on disk. The native API cannot express a different choice, the
Library cannot remove a selection, and the detail-page **Remove file** label
does not say whether it changes the filesystem. Removal needs one explicit
removal contract for movies, series and individual files without turning
record cleanup into an automatic disk cleanup feature.

Physical deletion crosses a stronger boundary than record removal. Recorded
paths can be stale, missing, malformed or outside a target's current library
root. Symlinks can redirect an apparently safe path. A multi-title request can
also delete some files before a later filesystem operation fails. Removing the
target record in that state would discard the paths needed to explain and retry
the failure.

## Decision

Native title and item-file removal accept `delete_files` / `delete_file`
options that default to `false`. Omission therefore preserves every physical
file and keeps the existing record-only behavior. The UI presents the option
as an unchecked checkbox every time a confirmation opens; cancellation sends
nothing and changes nothing. Download-client data and transfers are never part
of this operation.

This default matches the pinned upstream contracts used by Solarr's current
compatibility capture: Sonarr 4.0.19.2979 and Radarr 6.3.0.10514 both expose
`deleteFiles=false` on title deletion. Their separate import-exclusion choices
do not belong to this native removal slice.

The host deletes only an `ItemFile` path already recorded for the addressed
target. Before unlinking it, the host requires all of the following:

- the target has a stored root-folder identity and target path;
- the root-folder record still exists;
- the recorded root, target and file paths are absolute, and their lexical
  components place the target beneath the configured root and the file beneath
  the target;
- neither the target path nor any descendant path component is a symlink; and
- the final path is a regular file, or is already absent.

A configured root may itself be a symlink: its resolved directory is the
authorized root for that operation. Descendants are opened component by
component from the filesystem-root descriptor and then relative to the opened
library-root descriptor with no-follow flags; the final unlink is likewise
descriptor-relative. A concurrent symlink swap cannot redirect deletion after
authorization. A descendant symlink is refused even when it currently resolves
back inside the root.

One physical path can be recorded more than once. Whole-target deletion may
delete a path shared by sibling items of that same target because all of those
records leave together. Individual-file deletion refuses a path referenced by
any sibling item, and every removal refuses a path referenced by another
target. Shared ownership remains explicit instead of deleting a file another
live record still claims.

The configured root is resolved once, while containment uses path components
and descriptor-relative traversal, never string prefixes or a pre-unlink
candidate resolution that could follow a descendant link. A path that fails
these checks is left untouched. Directories,
special files, unrecorded paths and symlinked paths are never deleted. The
filesystem check and unlink live in the host service; clients cannot supply a
path.

An individual-file removal returns the item, recorded path, whether its record
was removed, and one of `preserved`, `deleted`, `already_missing`, or `failed`.
With deletion disabled, the record is forgotten and the physical status is
`preserved`. With deletion enabled, a deleted or already-missing file is
forgotten; a safety or filesystem failure retains the file record and returns
`failed` with the host reason. Retaining the record makes retry possible and
keeps the parent title and every other item unchanged.

Bulk title removal is a host operation over unique opaque target identities.
It returns one outcome per requested target and the file outcomes within it.
Targets are independent: one failure does not prevent another target from
being removed. With deletion disabled, target removal retains the existing
record-only transaction. With deletion enabled, the host first attempts every
recorded file for a target. It removes that target's records only when all
files are deleted or already missing. If any file fails, the target and its
failed file records remain while successful/already-missing file records are
forgotten. The surviving target therefore truthfully shows those items as
missing and retains every path still needed for retry. This is deliberate
partial progress with durable retry state, not rollback of filesystem effects
that cannot be made atomic with SQLite.

The existing single-target route uses the same service and response outcome as
the bulk route. The bulk route is the Library UI's contract and preserves
per-title outcomes after selection refresh. Neither route retries implicitly:
a response lost after a successful removal cannot be distinguished from a
stale second request.

The opt-in governs removal requests. Upgrade replacement is not one: an
upgrade always replaced the file it improved, and when configured naming files
the upgrade under a different path, ADR-0050 Decision 6 removes the superseded
recorded file through the same authorized unlink and reference checks, without
this opt-in.

## Alternatives and consequences

Deleting a target record even when one file fails would make the remaining
path invisible to Solarr and force manual recovery. Rolling back already
deleted files is impossible without a recycle-bin contract and extra storage.
Deleting an entire target directory would include extras and unrelated files
that have no managed-file record. Accepting client-supplied paths would move
host authorization into an untrusted caller. All are rejected.

The conservative path checks can refuse a legitimate library arranged through
symlinked target folders. That refusal is visible and recoverable through
record-only removal or a corrected root/path configuration. Missing files are
not failures because the requested disk state is already true, but their
`already_missing` status remains visible in the result.

## Executable acceptance

- API and service tests cover movie and series record-only removal, explicit
  deletion, already-missing files, permission/unlink failures, mixed target
  outcomes, retry, outside-root paths and file/parent symlinks using only
  temporary media.
- Individual-file tests prove both modes, default preservation, parent and
  sibling survival, failure retention and already-missing reporting.
- Native OpenAPI and the generated client preserve `false` defaults and expose
  all per-target/file outcomes.
- Desktop, phone and keyboard checks cover reachable long-list actions,
  named single/bulk confirmations, cancellation, unchecked reset on reopen,
  detail title/file removal, partial failures and the empty Library result.
