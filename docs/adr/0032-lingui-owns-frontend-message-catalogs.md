# ADR-0032: Lingui owns frontend message catalogs

- Status: accepted for Phase 3
- Date: 2026-08-24
- Scope: frontend message extraction, compilation, pseudo-localization and translation exchange
- Supersedes: ADR-0031 Decision 5

## Context

Phase 3.1 began with a typed in-process English record and a custom `en-XA`
transform. That was enough for the application shell, but Phase 3.2 introduces
counts, operational state sentences and translator-facing context. Adding ICU
plural/select syntax, extraction, validation and standard catalog exchange
after feature pages exist would make localization a cross-cutting rewrite.

Paraglide and Lingui were compared against the React 19, TanStack Start SPA,
Vite+, strict TypeScript and FastAPI-only production boundaries. Paraglide has
stronger generated parameter types and a smaller per-message output. Lingui has
the more mature extraction and translator workflow, native ICU messages,
standard PO catalogs, compiler-owned pseudolocalization and stable compiled
locale catalogs. Localized routing, one of Paraglide's strongest advantages,
does not materially help a same-origin admin SPA.

## Decision 1: Lingui owns catalogs behind the existing Solarr API

Lingui 6.6 is pinned for its core, React, CLI and configuration packages.
`frontend/src/i18n/message-manifest.ts` is the extraction source, PO is the
translator-facing format, and the checked-in TypeScript catalogs are strict CLI
output. Runtime code uses `@lingui/core` and `@lingui/react` behind the existing
typed `MessageKey`, `useTranslate()` and `useI18n()` interfaces. Routes,
navigation and components therefore do not change localization API during the
migration.

Dates, numbers and file sizes continue to use platform `Intl`. Lingui owns
messages, interpolation and future ICU plurals/selects; it does not replace
platform formatting.

## Decision 2: catalogs are precompiled, not transformed by Vite

The compatibility spike proved `lingui extract`, strict TypeScript catalog
compilation, React rendering, Vite+ checks, Vitest and TanStack prerendering.
It also found that Vite+'s Vitest runner does not apply Lingui runtime macro
transforms consistently. Macros therefore live only in the extraction manifest
and never in a runtime import graph. `lingui compile --strict --typescript`
produces deterministic modules that Vite+ consumes as ordinary TypeScript.

This is Lingui's supported CLI-precompilation path and keeps the pre-1.0 Vite+
boundary small. Adding the Lingui Vite or Babel plugin later requires a new
passing compatibility spike; feature code must not depend on runtime macro
execution until then.

## Decision 3: `en-XA` is compiler-owned

Lingui generates `en-XA` with visible brackets and 35% extension while
protecting ICU variables. `?locale=en-XA` and browser detection retain their
Phase 3.1 behavior. English is synchronously available during prerender and
first hydration, so the static shell cannot hydrate against a different
catalog. Future real locales may load as separate catalog chunks when they
exist; this decision does not add speculative empty locales.

Amended 2026-12-27: `en-XA` is such a chunk. It had been in the main file,
208 kB of the 1,353 kB that every visitor downloaded. `frontend/src/client.tsx`
imports the detected locale's catalog before it hydrates, so the prerendered
frame stands until the catalog is here. That frame's one label, the menu button,
is English; navigation and pages are never drawn in English first. If the catalog
cannot be fetched the page is in English, `lang` included, until a reload.
`tools/check_frontend_artifact.py` fails a build whose main file or pages
bring it along again.

## Workflow and rollback

1. Add or change a descriptor in `message-manifest.ts`.
2. Run `pnpm --dir frontend i18n:extract`.
3. Translate the resulting non-source PO catalog.
4. Run `pnpm --dir frontend i18n:compile` and commit PO plus compiled output.
5. Run `vp run check`, `vp run test` and `vp run build`.

PO origins name the manifest file without line numbers
(`@lingui/format-po` `lineNumbers: false` in `lingui.config.ts`), so
adding a message changes only its own entries rather than every origin below it.

Rollback is local and non-destructive: remove the Lingui packages/config and
restore ADR-0031's catalog runtime. No user data, API contract, route or locale
preference format changed.

## Consequences

- Feature copy can use ICU plurals/selects and translator comments before Phase
  3.2 pages multiply.
- PO catalogs can be exchanged with common translation systems.
- The source manifest and compiled catalogs are committed; stale extraction is
  detected by regenerating them and reviewing the diff.
- Message parameter names are validated by Lingui compilation, but the retained
  dynamic `t(key, values)` adapter cannot type each key's individual values.
- Lingui adds runtime and build dependencies and increases the current main
  client bundle by its runtime and the English catalog.

## Rejected alternatives

1. **Keep the custom catalog until real translations exist.** Plural and
   extraction conventions would then be chosen after feature copy had spread.
2. **Adopt Paraglide.** Its generated parameter types and tree shaking are
   attractive, but dynamic route/navigation IDs need function maps and its
   translator/catalog workflow is less established for Solarr's needs.
3. **Run Lingui macros in application modules.** The Vite+ test pipeline did not
   transform them reliably; checked-in CLI output is simpler and proved.
