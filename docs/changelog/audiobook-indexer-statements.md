### Added

- Audiobook searches and the feed now use the author, book title and language an
  indexer states beside a release's name, as Prowlarr passes them on. A release whose
  name leaves out the author is accepted when the indexer names the right one, and one
  stated to be in another language is refused.

### Changed

- An audiobook release is no longer grabbed automatically when the indexer states
  another author, title or language than the book or the release's name. You can still
  grab it by hand, unless every stated language differs from the book's.
