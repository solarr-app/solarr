### Changed

- Scheduled catalog refreshes now query TheTVDB's incremental `/updates` feed once per
  pass and skip full per-series lookups for shows TheTVDB reports unchanged, while still
  running local disk rescans and fetching changed shows and manual refreshes live.
