### Added

- Configurable host-wide default request allowances per media type under **Settings → Household → Requests** (`PUT /api/v1/requests/default-allowances` and `solarr request default-limits`). New and auto-created Requesters inherit live host defaults per media type without freezing overrides, while per-user custom limits remain supported.
- Inline request-limit summary (`Default` vs `Custom`), per-kind host-default inheritance toggles, and multi-select bulk limit editing and reset (`POST /api/v1/users/bulk-requests`, `solarr user bulk-requests`, `solarr user set-requests --use-defaults` / `--reset-kind`) in **Settings → Household → Users**.

### Changed

- Reorganized **Settings** into six domain-natural groups (**Media**, **Acquisition**, **Quality**, **Household**, **Integrations**, and **General**) with a dedicated **Household → Requests** section (`/settings/requests`) for the Household requests switch, default request limits, and default add destinations, leaving **General** focused on optional media shelves and the API key.
- Flattened the `/settings` index and Settings sections onto `bg-surface` with hairline dividers and responsive two-column form sections, matching Library, Activity, Discover, and Requests. Legacy `/settings/general#requests` links redirect to `/settings/requests#destinations`.
