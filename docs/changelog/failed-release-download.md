### Fixed

- One release whose download link fails no longer stops the automatic search for
  every item behind it. Only its own item waits before the next try.
- When a torrent file cannot be fetched, the message blames the release's download
  link instead of the download client. The log names a release that could not be
  grabbed, as a warning.
