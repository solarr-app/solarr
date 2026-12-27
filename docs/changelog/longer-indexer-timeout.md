### Changed

- A Newznab or Torznab indexer's timeout can be up to 90 seconds, for one that needs longer to answer, such as an indexer Prowlarr reaches through FlareSolverr. Searches, RSS sync, connection tests and the health check then wait that long for it; before, 30 seconds was the most. The default stays 10, and other indexers keep their limits.
