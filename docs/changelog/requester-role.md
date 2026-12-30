### Added

- A **Requester** role (beta, switched off by default) for someone at home: turn
  **Requests (beta)** on under Settings → General so they can search, request movies, TV
  seasons and audiobooks within a weekly limit, see which titles are already available, and
  follow their own requests and their dates without browsing your library. See
  [Let others request titles](docs/setup.md#let-others-request-titles).
- Settings → Users sets what each Requester may ask for, and Settings → General → Requests
  chooses the root folder and quality profile of requested titles, with an optional folder
  and profile for anime. Admins get a **Requests** page with everyone's requests.
- The `solarr` command switches requests on or off (`solarr request enable`/`disable`), sets
  Requesters' roles and limits, lists requests and sets their defaults, and the native API
  has routes under `/api/v1/requests`.

### Changed

- TVmaze titles of its type "Animation" now list the genre "Animation", in the library and
  in the Sonarr-compatible API, from the next lookup or refresh. Japanese ones now also count
  as anime for the proposed numbering, so series you already have can appear under
  **Numbering to review**.

### Fixed

- In the month view of the calendar, the days of the neighbouring months are easier to
  read.
