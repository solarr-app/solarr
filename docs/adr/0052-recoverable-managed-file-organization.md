# ADR-0052: Recoverable organization of managed files

- Status: Accepted
- Date: 2026-09-26
- Related: [naming](0050-media-owned-configurable-naming.md),
  [file deletion](0045-opt-in-managed-library-file-deletion.md),
  [operation guarantees](0051-domain-owned-operation-guarantees.md)

## Problem

Naming settings currently affect future imports. Users need to review and
apply those settings to existing managed files without overwriting files or
leaving a multi-item file half-recorded after an interruption. SQLite and the
filesystem cannot participate in one atomic transaction.

## Decision

A host-owned file-organization service owns durable previews, approved
selections, per-file effects and recovery. Media modules keep ownership of
naming through `import_layout`. Generic jobs schedule execution; they do not
own the manifest or decide whether a filesystem effect can be replayed.

### Scope and preview

Organization operates within a target's recorded folder. The current naming
layout supplies relative filenames and subfolders; the original extension is
retained. Changing a target's root or renaming its whole folder is outside this
slice. This follows the selected-file behavior in upstream
[Sonarr](https://raw.githubusercontent.com/Sonarr/Sonarr/develop/src/NzbDrone.Core/MediaFiles/RenameEpisodeFileService.cs)
and [Radarr](https://raw.githubusercontent.com/Radarr/Radarr/develop/src/NzbDrone.Core/MediaFiles/RenameMovieFileService.cs),
reviewed on 2026-09-26: previews use the existing target folder, preserve the
extension, and execution handles destination collisions per file. Solarr's
frozen selection and journal strengthen its explicit recovery acceptance.

A preview groups every item record naming the same source path within the
selected target into one indivisible entry. It freezes the target folder and
authorizing root key/path (a recorded, live root folder is required),
source/destination, exact item-record identities, item keys and source identity
(device, inode, size and modification time). Item labels are presentation, not
identity. Another target recording the same source path is blocked until shared
asset ownership is defined. Separate hardlink names are not shared records.

Preview distinguishes ready, unchanged and blocked entries. Reasons include
missing/non-regular sources, symlinks, paths outside the recorded target/root,
existing destinations, conflicting recorded ownership, converging proposed
paths and unsupported cross-filesystem moves. Case-only aliases on a filesystem
that resolves both names to the same file are refused rather than overwritten.
Preview does not move files or silently select other targets.

### Approval and execution

A persistent preview ID identifies its immutable manifest. Apply accepts a
nonempty set of ready entry IDs. The first accepted selection is frozen in the same SQLite transaction as the domain state and queued job; scheduling
follows that commit. The same request rejoins it, and a different selection is a
conflict. Explicit retry operates only on unresolved entries from that approved
selection. A later naming change never changes approved destinations. Changed
source records, root/target location or source identity require revalidation and
may require a new preview.

The bounded implementation supports same-filesystem hardlink publication only:

1. Under coordinated managed-file mutation, revalidate the frozen source,
   exact grouped records, current containment and destination ownership. Open
   directories without following symlinks and use descriptor-relative effects.
2. Persist intent before creating the destination. Publish with `os.link`
   without replacing any existing name. `EXDEV` or unsupported hardlinks yield
   a per-file failure with the original and records preserved; do not copy or
   fall back to an overwriting rename. Flush affected directories for persisted
   publication checkpoints; this is not a general hardware-failure guarantee.
   After linking, descriptor-stat the destination and require the frozen source
   identity before database commit: external writers do not honor the host lock.
   Unexpected identity preserves evidence and fails instead of adopting the file.
3. In one database transaction, compare and set all grouped ItemFile paths and
   the journal's recorded phase. Preserve record IDs, quality, provenance and
   compatibility identity. A record-by-record loop is not sufficient.
4. Only after that commit, unlink the old managed source name after verifying
   its identity and that no record still names it. Preserve every other hardlink.
   Retain a cleanup failure for explicit retry, with records pointing to the
   published destination. Flush the source parent after unlink before marking
   completion. Never delete by inode or promise reclaimed space. Directory
   creation is descriptor-relative/no-follow; a crash may leave harmless empty
   directories, which are never recursively removed.

The existing host write coordinator serializes filesystem publication, record
updates and removals. Manual import's publication must participate in that same
critical section; any staging/copying remains outside it, followed by fresh
ownership and source-identity validation. Stages belong to one attempt; remove
only that owned stage, never a wildcard matching another attempt. This avoids a
new lock hierarchy. Durable domain records
remain available when a target is removed; stale or missing ownership prevents
later replay and does not erase evidence.

### Restart and uncertainty

Under the write coordinator, before admitting imports, removals or organization
requests, reconcile approved interrupted entries
using the frozen identity and recorded phases. The exclusive database lease
protects against concurrent offline/CLI writers. Do not initiate an unstarted
link automatically. A published destination with the approved identity can
advance grouped records and source cleanup. Records already at the destination
can finish verified cleanup; a missing source with matching destination and
records is complete. A source-only unstarted entry awaits explicit retry.

Mixed records, replaced files, unrelated destinations, missing evidence or
changed ownership are failures requiring review; preserve remaining files.
Recovery goes forward through an approved effect, never through destructive
rollback. Keep per-file results after process restart and response loss. No
cancellation contract or finite shutdown bound for stalled filesystem calls is
promised; storage stays open while a running worker drains.

### Native API and UI

Native endpoints create a target preview, apply its entry selection, read an
operation, list recent target operations and retry unresolved approved entries.
The domain response includes operation state, selected IDs and each entry's
source, destination, labels, status and explanation. Internal fingerprints and
journal phases are not client policy. There is no new compatibility endpoint.

An "Organize files" action in the target header's media panel opens a review
dialog (Sonarr Preview Rename / Radarr Rename parity) rather than an in-flow
panel. Opening it makes the preview, unless the latest operation still needs
a person or an approval's answer was lost; a preview replaces the title's earlier
unapproved one, so recent operations are the ones that did something. The dialog
lists files that would move or cannot, counts those already named right, and offers
file-based selection, application results and retry. Recent operations remain
reachable after reload through the dialog's bounded recent-operation selector,
including an older failed receipt after a newer preview; results are not only a
transient toast. A queued, running, partial or interrupted latest operation is
named on the header action itself, so unresolved work stays visible unopened. Lists have bounded rendering on desktop and phone, and every selection
and action supports keyboard use. The UI does not infer filesystem ownership.

## Alternatives and consequences

- Direct rename risks replacing a destination and cannot atomically update all
  item records. A hardlink, journal commit and verified unlink leave a recoverable
  copy at every boundary.
- Cross-filesystem copying adds long-running staging, cancellation and storage
  capacity policy. It is explicitly refused in this slice; a future copying
  extension needs its own acceptance and must follow ADR-0051.
- A universal operation/asset framework is unnecessary. Existing item records
  suffice for single-target groups; cross-target shared assets stay blocked.
- The operation changes managed media paths only. Sidecar migration and broad
  directory cleanup are not implied. Preview and failures must make the actual
  supported paths clear.

## Verification

Use disposable files to prove multi-item grouping and atomic record updates,
collisions, preserved external hardlinks, symlink/source replacement refusal,
EXDEV failure, restart at publication/record/unlink boundaries, repeated requests,
and concurrent manual/completed import and removal. Exercise native persisted
reads plus desktop/phone/keyboard preview, selection, results and recovery.
