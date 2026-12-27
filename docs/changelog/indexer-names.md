### Fixed

- The manual search dialog, the blocklist, `solarr release search`, `solarr blocklist list` and
  import notifications name an indexer as you named it, instead of by an internal id such as
  `sonarr:indexer:23`. The dialog's filter matches that name too.
- A search that failed because every indexer was unavailable names those indexers the same way.
