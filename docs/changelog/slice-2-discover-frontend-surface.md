### Changed

- **Breaking:** Bare `/requests` now opens the requests list (**My requests** for Requesters and Editors, **Requests** for Admins), while `/discover` is the discovery home. Title and person pages moved to `/discover/{kind}/{namespace}/{value}` and `/discover/people/{namespace}/{value}`. Legacy `/requests?tab=discover` links and `/requests` links carrying discovery query parameters (`kind`, `query`, `feed`, `hideAvailable`) redirect automatically to `/discover`; update bookmarks that expected bare `/requests` to open discovery.
- The **Requests (beta)** toggle in **Settings → General** is now labeled **Household requests** and gates Requester accounts, automatic external Requester sign-in, and weekly limits only. Admins, Editors, and Viewers can always browse **Discover** (`/discover`), and Admins and Editors keep `/requests` open even when Household requests is switched off.
- **Settings → General** now labels the destination panel **Default add destinations** and keeps it visible regardless of the Household requests toggle so defaults can be configured before enabling requests or adding from Discover.
- The Frontend header now shows a clean **Solarr** brand mark with no `[Requests]` pill. Operators switch between **Discover** (in the Manage sidebar and phone drawer) and **Manage** (in the Frontend top bar and phone drawer), and clicking a title row in Admin's `/requests` list stays in the Frontend on `/discover/...` with a secondary **Library** link on held titles.

### Added

- Operators can now use **Discover** across enabled media types without requiring household defaults to be set first: Viewers browse read-only (no request button or weekly quota), Editors can submit and view/remove their own requests, and Admins keep full access.
- **Preferences → Start page** now offers **Automatic** (lands on **Discover** once local setup is complete, or **Library** before setup finishes) alongside an explicit **Library** choice and **Discover**. Existing `version: 1` preferences upgrade automatically to `version: 2`, rewriting a saved `requests` start page to `discover`.
