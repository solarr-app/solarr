### Added

- **Discover** (`/discover`) now supports unified operator intake for Admins and Editors: unheld titles open a compact Add modal pre-filled with configured **Default add destinations** (root folder, domain-filtered quality profile, movie minimum availability, or series numbering), held unmonitored titles add in one click even when defaults are unset, and held titles show **Open in Library**.
- Discovery cards, search results, and spotlight slides now display live local library status overlays for Admins, Editors, and Viewers via chunked batch resolution (`POST /api/v1/library/resolve/batch`). Requesters never call library resolution endpoints.
- Added `GET /api/v1/library/resolve`, `POST /api/v1/library/resolve/batch`, and the `solarr library resolve` CLI command (`--media-kind`, `--namespace`, `--value`). `POST /api/v1/requests` accepts optional operator-only override fields (`root_folder`, `profile`, `minimum_availability`, `numbering`; refused with `403` for Requesters), and `GET /api/v1/requests/defaults` is now readable by Editors as well as Admins.

### Changed

- The standalone **Add** entry has been retired from the Manage sidebar. Existing `/add` links and bookmarks redirect (`replace`) to `/discover` while preserving `kind` and `query` for Admins, Editors, and Viewers; Requesters visiting `/add` continue to receive `404`.
- The Command Palette stays available inside the Manage console using the shared `add-form.tsx` modal, and its fallback search action now opens `/discover?query=…`. Empty-library and Library-tab add links now open `/discover`.
