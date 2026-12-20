# ADR-0031: semantic tokens and Solarr-owned primitives own the web vocabulary

- Status: accepted for Phase 3; Decision 5 superseded by ADR-0032
- Date: 2026-08-24
- Scope: design tokens, themes, component ownership, translation, shell layout
- Builds on: ADR-0030 and PLAN.md Phase 3 slice 3.1

## Context

Phase 3.0 shipped a toolchain and a single health tracer with hand-written CSS
and an inline message map. Slice 3.1 has to produce the vocabulary that every
later feature page uses. The failure mode to avoid is the usual one: pages that
each invent their own colours, spacing and loading behaviour, after which
themes, contrast, localization and accessibility can only be retrofitted.

The phase requirements are explicit that these are acceptance criteria rather
than polish: light, dark and high-contrast themes; density; motion; translatable
strings from the first commit; keyboard operation; announced state changes; and
survival of pseudo-localization.

## Decision 1: semantic tokens are the only styling vocabulary

`frontend/src/design/tokens.css` declares colour, typography, spacing, density,
elevation and motion as named meanings — `surface`, `fg-muted`, `accent`,
`status-critical`, `height-control`, `spacing-panel`, `shadow-overlay` — and
resets Tailwind's default `--color-*`, `--font-*`, `--text-*`, `--radius-*`,
`--shadow-*` and `--ease-*` namespaces to `initial`. Utilities such as
`bg-white` or `text-red-500` therefore do not exist, so a feature page cannot
reach a raw palette value even by accident.

Theme values live on the document element under `[data-theme]`, and Tailwind's
`@theme inline` makes utilities reference those custom properties directly, so a
theme change is a value substitution rather than a re-render. Density and motion
are the same mechanism: `[data-density]` changes one control height and two
paddings, and `[data-motion='reduced']` (plus the `prefers-reduced-motion`
media query) zeroes the duration tokens, which is why honouring the preference
needs no component code.

## Decision 2: one high-contrast theme, not a light and a dark variant

High contrast is a third theme rather than a modifier of the other two. Every
pair in it clears WCAG AAA for body text, elevation becomes a border because
shadows are `none`, and status tone always ships with its own text label so
colour is never the only signal. A dark high-contrast theme is deliberately not
offered: it doubles the surface to verify for a preference combination that the
platform queries cannot distinguish today.

## Decision 3: React Aria is wrapped, never used directly by features

`frontend/src/ui` owns `Button`, `TextField`, `Select`, `RadioGroup`, `Drawer`,
`Panel`, `StatusPill` and the pending, empty and error patterns. Feature code
imports from `../ui` and never from `react-aria-components`, so focus
management, press behaviour across pointer types, overlay dismissal, label
association and token use stay in one reviewable place. The shared state
patterns are part of that contract: pending is a live region, error is an alert
with a keyboard-reachable retry, and empty invites an action.

## Decision 4: the shell resolves its breakpoint in JavaScript

Above 64rem navigation is a persistent rail; below it the same navigation model
is a dismissable drawer. Only one of the two is in the document at a time,
because two navigation landmarks and two copies of the appearance controls would
be announced twice and would collide on their accessible names. The query is
read through `useSyncExternalStore` with a `false` server snapshot, so the
prerendered shell is the narrow layout and hydration does not mismatch.

## Decision 5: strings come from a typed catalog with a pseudo-locale

Superseded by ADR-0032. The public `MessageKey`, `useTranslate()` and `Intl`
formatting boundary remains; Lingui now owns extraction, PO catalogs, ICU
compilation and pseudo-localization.

`frontend/src/i18n` holds the English source catalog, keyed by surface, and
derives the `en-XA` pseudo-locale from it. Pseudo text doubles vowels, adds a
padding run so growth is at least a third, brackets both ends so clipping is
visible, and preserves `{placeholder}` names. A missing translation falls back
to the English source string, never to a key. Dates, numbers and file sizes go
through `Intl` against the source language when the pseudo-locale is active.
`?locale=en-XA` selects it, so a reviewer can share the link.

## Decision 6: planned navigation is a development signpost

The navigation model lists the operator's daily loop, but sections whose routes
do not exist yet render as plain text and only in development builds. A release
build shows what works. Tests pass the full model explicitly rather than
depending on the build mode.

## Consequences

- Tailwind CSS v4 and `react-aria-components` join the pinned dependency set,
  along with `axe-core` and `@types/node` for the test gates.
- `/component-states` is a real route that renders every component in every
  state; it is the surface a reviewer uses to check a token or component change
  across theme, density and locale before a feature page depends on it.
- Feature slices 3.2 onward add pages, not primitives. A page that needs a new
  primitive extends `frontend/src/ui`, which keeps the accessibility and token
  review in one place.
- jsdom applies no stylesheet, so colour contrast is asserted against the token
  definitions rather than against rendered pixels; rendered contrast is a 3.5
  browser check.

### Amended 2026-08-25, from Phase 4's shell search wrapper

Decision 3 says accessibility decisions are made once, in `frontend/src/ui`.
Building the combobox for the shell library search established what that costs:
React Aria has behaviours that a wrapper can silently switch off, and the wrapper
is the only place anyone will look for them afterwards. Two are recorded here
because they are consequences of wrapping rather than facts about one component.
`frontend/README.md` carries the practice they imply; this states the rule.

- **Controlling more of a primitive than the wrapper needs can disable part of
  it.** Pinning the combobox's `selectedKey` to null expressed something true —
  choosing an option is an action, not a value the control then holds — but
  controlling selection stalls React Aria's revert path, and Escape stopped
  dismissing anything. The general form is that each piece of state a wrapper
  takes control of is a piece of behaviour it becomes responsible for
  reimplementing, and the loss is silent. Take control of what the caller must
  own, and leave the rest.
- **An open overlay hides every live region outside it.** React Aria calls
  `ariaHideOutside` when a popover, modal or drawer opens, so anything outside
  that subtree — an `sr-only` `role="status"` beside the trigger, for instance —
  becomes `aria-hidden` and is announced to nobody. This binds `Drawer` and any
  future overlay as much as the combobox: a live region describing an overlay's
  contents belongs inside the overlay. It is also the clearest case for the
  phase requirement that announced state changes are acceptance criteria — the
  region rendered, read correctly in the DOM, and reached no one, so only a
  test that queries by role rather than by text can tell the difference.

## Rejected alternatives

1. **Hand-written CSS with no utility layer.** It works for one page and drifts
   immediately across many; the reset-plus-`@theme` arrangement gives the same
   discipline with an enforced vocabulary.
2. **Tailwind's default palette alongside semantic tokens.** Both would be
   reachable, and the raw one is always shorter to type.
3. **Using React Aria components directly in feature code.** Accessibility
   decisions would then be made per page and reviewed per page.
4. **CSS-only responsive navigation.** Rendering both layouts and hiding one
   duplicates landmarks, labels and form controls in the accessibility tree.
5. **A general-purpose i18n runtime.** This was the initial 3.1 decision and is
   retained here as history. ADR-0032 supersedes it before feature-page copy
   makes plurals, selects, translator context and catalog exchange expensive to
   retrofit.
