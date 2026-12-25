### Added

- `solarr --output json|text` (short `-o`) chooses how any command prints its
  result. Text shows lists as tables and single items as `name: value` lines.

### Changed

- **Breaking:** `solarr` now prints text when its output is a terminal. Pipes, files
  and `$(…)` still get JSON. A script that reads JSON from a terminal needs
  `--output json`.
