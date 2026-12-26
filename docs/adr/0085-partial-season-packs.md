# ADR-0085: A season pack may be taken for some of its episodes

Status: accepted (2026-12-26).
Amends: ADR-0022 Decision 5 and ADR-0061 Decision 4 (every present file is a bar).
Issue: [#34](https://github.com/solarr-app/solarr/issues/34).

## Problem

A pack was refused when any episode it covers had a file good enough to keep.
After a few single episodes were imported, no pack could fill the rest of the
season, and only a manual grab got past it.

## Parity

Read 2026-12-26 on Sonarr `develop`. `UpgradeDiskSpecification` counts, for a
`FullSeason` release, the episodes without a file plus those whose file it would
upgrade, and compares their share with *Season Pack Upgrade*: `All` (the default),
`Threshold` with a percentage (default 100), or `Any`. The setting is on Media
Management and applies to every automatic grab. Import checks each file by itself
(`UpgradeSpecification`). Sonarr's stable v4, which the compat API emulates, does
not have the setting, so no compat shape changes.

## Decision 1: one host setting with upstream's modes and default

`season_packs.upgrade` (`all`, `threshold`, `any`) and `season_packs.threshold`,
on `GET/PUT /api/v1/settings/season-packs`, `solarr settings season-packs` and
Media management. The gate judges every present file as before; the setting only
decides how many may fail. A refusal says how many episodes the pack would add or
improve, what the setting requires, and the first file's reason.

- The threshold is a whole percentage from 1. Upstream also takes 0, which accepts
  a pack that improves nothing; no mode here does.
- It covers search, RSS sync and what a manual search shows as accepted. RSS sync
  used to drop a pack before judging it when one episode had a good enough file; under
  `threshold` and `any` it judges the pack when any episode could improve.
- One present file still refuses the whole pack when only the gate protects it, as
  upstream's `UpgradeAllowedSpecification`, `RepackSpecification` and
  `ProperSpecification` do in every mode: the pack is better and the profile allows no
  upgrades, or the pack is a repack by another group or, from RSS sync, a proper of
  an old file. Import would replace these files.
- Every other gate stands: a pack is still refused for a single requested episode,
  an unmonitored or unaired episode, or one already downloading. The periodic search
  asks for one episode at a time, so it takes no pack; RSS sync and a season search do.
- At equal grade a pack still ranks before a single episode (ADR-0061 Decision 5), so
  `any` may download a season although the missing episode was offered alone.

## Decision 2: the media module says what a pack is

`ClaimScopedModule.claim_pack` returns what to call the items of a release that brings
a file for each of them, or None. The TV module answers for whole seasons, as
upstream's `FullSeason`. A multi-episode release is one file, so it must still improve
every episode it holds.

## Decision 3: import never makes a kept episode worse

Import already refuses, per file, a lower quality, revision or score than the present
file's. It ignored a present file whose quality the profile does not list, because the
gate had refused such a release. A pack can now pass the gate for its other episodes, so
for a release of several items the registry's quality order decides there too. This also holds
for a pack a person grabs: the better file stays.

The gate's count is not a list of files to keep. As upstream, import asks only whether
a file is worse: a present file that met the cutoff is replaced by a better one, and an
equal one is replaced too. A pack that placed any
file is imported, and what it kept is a note. A pack that placed none still fails and,
unless a person chose it, is blocklisted: it added nothing and would be grabbed again.

## Decision 4: a pack that was imported is not grabbed again for what it lacked

An episode missing from the pack stays missing, and `any` would accept the same pack on
every pass. A pack that would keep some files is refused when an acquisition of these
episodes already imported a release of that name or link, also when its queue entry was
cleared since. Upstream's
`AlreadyImportedSpecification` guards only grabs whose imported quality differed.

The cost: when one of the pack's own episodes is deleted later, the same pack is not
grabbed for it automatically. A single episode, another pack or a manual grab is.

## Alternatives

- **A per-profile setting.** Finer, but upstream's is one host setting, and a profile
  serves movies too.
- **Skip the kept episodes in the download client.** Clients differ in whether they can
  select files, and usenet clients cannot.
