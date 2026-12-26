### Added

- **Settings → Media management → Season packs** lets Solarr grab a season pack when
  only some of its episodes are missing or would improve: every episode (as before, and
  the default), a share of them, or any. The import fills the gaps and keeps each
  file that is already better. `solarr settings set-season-packs` sets it too.

### Changed

- A refused season pack says how many of its episodes it would add or improve.
- Importing a season pack, including one grabbed by hand, no longer replaces a file of
  a better quality that the profile does not list.
