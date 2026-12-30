### Added

- Choose how a series is numbered (Standard, Daily or Anime) when adding it, on its
  page, or for several series at once in the Library. It decides which indexer
  categories are searched and how new files are named. In the terminal:
  `solarr library numbering` and `--numbering` on `library add` and `library bulk-edit`.
- **Numbering to review** in the Library lists the series you already have whose
  metadata suggests another numbering, such as anime added in Solarr before this
  version. Solarr does not change them by itself.

### Changed

- Sonarr-compatible clients set the numbering through `seriesType`, on add and on
  update. As in Sonarr, a request that leaves it out means `standard`.

### Fixed

- Anime added in Solarr, or requested, is numbered and searched as anime. Before,
  only series imported from Sonarr were.
- Updating a series through the API or `solarr series update` without naming its
  numbering no longer resets it.
