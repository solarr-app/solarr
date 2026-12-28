# ADR-0081: ItemFile stays the record of a file; no physical-asset table

Status: superseded (2026-12-28; accepted 2026-12-19).
Superseded by: [ADR-0091](0091-multi-file-item-assets.md), which keeps the
six requirements below and says how each is met.
Builds on: ADR-0016 (SQLite library adapters), ADR-0025 (compat resource IDs),
ADR-0052 (file organization), ADR-0053 (cleanup review), ADR-0071 (freeing
download-client space), ADR-0078 (files deleted outside Solarr).

## Problem

`ItemFile` says which file one item holds: one row per owner, target and item,
naming a path, quality, size and release. Cleanup and organization act on
physical files, which are not the same thing: two episodes can share one, one
file can have several names, and a name can outlive its file. Does that need a
separate model of physical assets?

## Scenarios

Each was checked against the code and the named tests.

| Scenario | What happens today | Evidence |
| --- | --- | --- |
| Movie editions | Each edition is an item with its own row. Two editions never take one path. | `test_an_import_refuses_a_destination_recorded_for_a_sibling_item`, `test_a_multi_edition_work_is_one_movie_whose_files_are_the_union` |
| One file, several episodes | One row per episode, all naming the path. Moves and whole-target removal treat them as a group; removing one episode's file is refused. Sizes count each path once. | `test_a_multi_episode_file_records_every_episode_it_covers`, `test_individual_removal_refuses_shared_paths_but_whole_target_allows_siblings`, `test_a_multi_episode_file_counts_its_size_once` |
| One path, two titles | Refused by import, removal and organization. Neither title's file is touched. | `test_an_import_refuses_a_destination_recorded_for_another_target`, `test_whole_target_refuses_a_path_referenced_by_another_title`, `test_a_file_another_title_also_records_is_not_organized` |
| Hardlinks | Decided by a live device and inode comparison when a transfer is freed or a file is moved. Another name for the same bytes is left alone. | `test_removing_an_imported_entry_with_its_data_removes_its_transfer_not_the_library_file`, `test_organizing_one_name_preserves_an_external_hardlink` |
| Missing files | The record is forgotten only while the root folder is present and no move is running. | `test_missing_files.py` |
| Interrupted moves | The operation's journal holds the frozen source and destination and reconciles at restart before the records change. | `test_restart_reconciles_publication_before_the_grouped_record_commit` |

## Decision

Keep `ItemFile` and change no schema. The three concerns are already apart:

- **Catalog** (titles, episodes, editions) belongs to the media modules.
- **Policy** (monitoring, profiles, tags) is keyed by target and item.
- **Inventory** (`item_files`) is keyed by the same opaque keys, so replacing a
  catalog record does not discard what is on disk.

Which bytes a name reaches is a fact of the filesystem, and it changes without
Solarr. It is read when an operation needs it, and an operation's journal holds
it for that operation only. A stored copy would be a second, staler answer.

For the same reason the database cannot say how much space a removal frees:
another hardlink, a snapshot or a client still seeding can hold the bytes.
Sizes are shown as file sizes, not as reclaimable space.

## Accepted boundaries

- An item holds one file.
- Episodes sharing a file repeat its quality, size and release on each row.
- Each such row has its own compat `episodeFileId`; Sonarr gives them one.
- Two titles naming one path are refused, not co-owners.
- Sizes are deduplicated by path, not by inode.
- `file_count` counts distinct paths in Cleanup and items with a file in the
  Library.
- Organization moves files within one filesystem.

## What would reopen this

- A client that needs one shared `episodeFile` ID for several episodes.
- Several kept versions of one item.
- Deliberate ownership of one file by two titles.
- Cleanup that deletes without a person reviewing it.

Hardlink space, probed media facts, subtitles and moving one title to another
root folder are not reasons: each works on the current records.

## Requirements for any later split

A later `physical_assets` table must:

1. Never use device and inode as an asset's stored identity. They are reused
   and differ between mounts.
2. Keep issued `compat_resource_ids`, retire those it replaces and never reuse
   one.
3. Carry the `target_revisions` and `catalog_generation` triggers, or held reads
   go stale (ADR-0079).
4. Migrate probed media facts without loss, and leave subtitles read from disk
   (ADR-0069, ADR-0070).
5. Start only with no organization operation unfinished.
6. Be qualified on a copy of real data: every file reference and compat ID
   preserved, with refusal, deletion and interrupted recovery retested.

## Alternatives considered

- **A `physical_assets` table now.** It would remove the repeated attributes and
  give one `episodeFile` ID. No scenario above fails without it, and it would
  rewrite import, removal, organization and the compat projection together.
- **Storing the inode on `item_files`.** It goes stale on any copy, restore or
  remount, and a wrong match can delete a file.
- **Letting two titles co-own a path.** Every removal and upgrade would then
  need a rule for the other owner; refusing keeps both files.

## Consequences

Cleanup, organization and transfer removal keep their own checks at the time
they act. New code that deletes or moves a file must do the same: ask which
records name the path, then compare the file itself.
