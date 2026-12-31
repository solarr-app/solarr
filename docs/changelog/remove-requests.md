### Added

- Requesters can now remove their own requests from **My Requests** and from a title's page or season list, and admins can remove any request from **All Requests** or with `solarr request remove <id>` (`solarr request list` now includes an `ID` column). Removing a request clears it from lists and badges without changing library monitoring, downloads, or weekly limits.

### Changed

- Requesting a title now shows a simple confirmation notification instead of a persistent background search-polling toast, and on mobile the quick-inspect sheet closes automatically once the request succeeds.
