### Added

- A **Requester** role for someone at home: they search, request movies, TV seasons and
  audiobooks within a weekly limit, see which titles are already available, and follow
  their own requests and their dates. They cannot browse your library. See
  [Let others request titles](docs/setup.md#let-others-request-titles).
- Settings → Users sets what each Requester may ask for, and Settings → General → Requests
  chooses the root folder and quality profile of requested titles, with an optional folder
  and profile for anime. Admins get a **Requests** page with everyone's requests.
- The `solarr` command sets Requesters' roles and limits, lists requests and sets their
  defaults, and the native API has routes under `/api/v1/requests`.

### Changed

- TVmaze titles of its type "Animation" now list the genre "Animation", in the library and
  in the Sonarr-compatible API, from the next lookup or refresh. Japanese ones now also count
  as anime for the proposed numbering, so series you already have can appear under
  **Numbering to review**.

### Fixed

- In the month view of the calendar, the days of the neighbouring months are easier to
  read.
