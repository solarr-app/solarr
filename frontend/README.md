# Solarr frontend

The browser client for Solarr: library, wanted, calendar, queue, history,
import, cleanup, settings and system pages, built on a Solarr-owned design
system over React Aria, TanStack Router/Query and Lingui.

Use Node 24.19.0 and pnpm 11.22.0 (the root `packageManager` pin). From the
repository root:

```sh
pnpm install --frozen-lockfile
./node_modules/.bin/vp run check
./node_modules/.bin/vp run test
./node_modules/.bin/vp run build
uv run python tools/check_frontend_artifact.py
uv build --wheel
```

The local build writes disposable output under `src/solarr/web/`, which is
ignored. `uv build --wheel` performs the frozen install and frontend build again,
canonicalizes the volatile TanStack timestamp, and embeds the client in the
wheel. Do not commit anything under `src/solarr/web/` (ADR-0033).

Regenerate the native API contract and client after changing a FastAPI route:

```sh
uv run python tools/export_native_openapi.py
pnpm --dir frontend generate:api
uv run python tools/check_frontend_generated.py
```

The production build lands temporarily in `src/solarr/web/client` and is
packaged in the Python wheel. FastAPI remains the only runtime server
(ADR-0030, ADR-0033).

## Layout

| Path                 | Owns                                                                   |
| -------------------- | ---------------------------------------------------------------------- |
| `src/design/`        | Semantic tokens, theme and density preferences, the shell breakpoint   |
| `src/i18n/`          | Lingui PO/compiled catalogs, typed adapter, pseudo-locale, `Intl`      |
| `src/ui/`            | Solarr-owned React Aria wrappers and the shared state patterns         |
| `src/shell/`         | Navigation model, application shell, appearance controls               |
| `src/routes/`        | Route definitions; each declares its page heading through `staticData` |
| `src/routing/`       | Typed search-parameter state shared by routes and links                |
| `src/features/`      | Page and workflow components the routes render                         |
| `src/api/`           | Query/mutation options, live change feed, host error mapping           |
| `src/api/generated/` | Generated from `../src/solarr/openapi.json`; never edited by hand      |
| `src/test/`          | Media-query control, axe assertions, provider-aware render             |

## Working rules (ADR-0031)

- Style with semantic utilities only — `bg-surface`, `text-fg-muted`,
  `border-s-status-critical`, `h-control`, `p-panel`. Tailwind's default palette
  and type scale are reset to `initial`, so raw utilities do not exist.
- Import components from `../ui`, never from `react-aria-components`.
- Every visible string is declared in `src/i18n/message-manifest.ts`. Run
  `pnpm --dir frontend i18n:extract` and `i18n:compile` after changing it;
  commit the PO and compiled TypeScript catalogs. Sample component-state data
  is data, not interface copy (ADR-0032).
- Themes swap values under `[data-theme]`; density under `[data-density]`;
  reduced motion zeroes the duration tokens. None of this needs component code.

## Testing a wrapper's accessibility

Serious and critical axe findings fail every covered surface (`src/test/axe.ts`),
but axe only sees the tree it is given. Two rules cover what it cannot:

- **Query by role, not by text.** `getByRole('status')` asserts that a live
  region is _exposed_; `getByText(...)` only asserts that a string was
  rendered. The difference is a whole class of silently inaccessible control:
  the shell search's result count was rendered and announced to nobody for its
  first two revisions, and a text query would have passed and shipped it.
- **Drive the control the way a keyboard user does** — open it, arrow through
  it, dismiss it — and assert where focus landed. A wrapper can satisfy axe in
  its resting state and be unusable in its active one.

### React Aria behaviours the wrappers have to preserve

Two that cost real time to find. Both are correct React Aria behaviour, and
both are invisible until something is driven by keyboard or queried by role.

- **Controlling `selectedKey` can disable Escape.** Pinning a combobox to
  `selectedKey={null}` — the obvious way to say "choosing is an action, not a
  stored value" — makes selection controlled, which stalls React Aria's revert
  path, and Escape then dismisses nothing. Bisected against an unwrapped
  `ComboBox`: controlled text, `allowsEmptyCollection` and `menuTrigger="input"`
  each still close; adding `selectedKey={null}` does not. Leave selection
  uncontrolled and let the caller own the text (`src/ui/combobox.tsx`).
- **An overlay hides every live region outside itself.** React Aria calls
  `ariaHideOutside` when a popover, modal or drawer opens, so anything outside
  that subtree — including an `sr-only` `role="status"` sitting beside the
  trigger — becomes `aria-hidden` and is announced to nobody. A live region
  that describes an open overlay's contents belongs _inside_ the overlay.

## Reviewing a change

`pnpm --dir frontend dev` then:

- `/library` — the application (`/` redirects here). The dev server proxies
  `/api` to a host on `127.0.0.1:8989`; the
  [development lab](../docker/dev/README.md)'s `up --dev` mode runs both.
- `/component-states` — every component in every state.
- Theme and density controls live at the bottom of the navigation rail, or
  inside the drawer below 64rem.
- `?locale=en-XA` renders Lingui's compiler-generated pseudo-locale: text is
  bracketed and expanded while ICU variables stay intact. Anything still in
  plain English is a hard-coded string.
