### Changed

- The log line of a search that accepts no release counts the refused releases by
  reason and names the one that came closest, with what refused it. Scheduled
  searches log it too, without turning on debug logging.
- A failed search's message is one short line: how many releases it found, and how
  many indexers were unavailable. System status names those indexers.
- The automatic search's summary tells searches that returned no releases from those
  whose releases were all refused.
