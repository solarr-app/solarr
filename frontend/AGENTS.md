# Frontend test ownership

Read the repository `AGENTS.md` first. The frontend test cleanup ledger and
report in `docs/frontend-test-cleanup-*` record why contracts moved. When writing
or changing a test, also follow
[test contracts](../docs/development.md#test-contracts-not-implementation); when
removing or replacing a guard, run its
[mutation procedure](../docs/development.md#prove-a-test-catches-its-bug).

- From the repository root, run `vp run @solarr/frontend#test` and
  `vp run @solarr/frontend#check`. A bare `vp test run` there also collects
  `.claude/worktrees/`, so its failures can come from stale copies.

- Keep one primary behavioral owner for each contract. A second layer needs a
  distinct transport, routing, lifecycle, or accessibility risk.
- Prefer an existing rendered journey to a second fixture testing the same
  helper or state. Preserve exact request bodies, request counts, accessible
  names, and refusal details when moving assertions.
- Do not reduce case counts by nesting unrelated scenarios, repeated
  mount/unmount blocks, or hidden parameter loops inside one test.
- A query test does not replace a hook lifecycle test. Initial session refusal,
  later revocation, and transport failure have distinct observable outcomes.
- Calendar vocabulary must be asserted against each event; a page containing
  every state word does not establish which event owns which state.
- Missing i18n entries can fall back to their message IDs. Translation checks
  must reject that fallback, not merely compare against English.
- Test the serialized pre-paint script in an isolated execution context. Calling
  its source function directly does not prove that its serialized form works.
- Keep fixtures inside real host contracts. Format conflicts that appear after
  preview are possible; two same-key records both marked non-conflicting in one
  translation response are not.
- JSDOM has no layout, so a class assertion only restates the source. Put layout
  contracts (position, width, aspect, wrapping, overflow) in a measured
  `docker/web-verify/specs/run.mjs` check such as `row-geometry`, run at desktop
  and phone viewports. Moving an existing class assertion there needs the browser
  check passing and its mutation caught before the assertion is deleted.
- These browser checks are outside pre-push, so nothing runs them automatically.
  After changing Add, Library, Downloads or History rows, filters or posters, run
  `uv run python tools/ui_verify.py --route /library --check row-geometry` with
  no viewport flag, then with `--viewport phone390x844`.
- A `vi.mock` of a shell or page component may hold only markers. Render the real
  component under its router and query providers where it can run;
  `-root-loading.test.tsx` shows how.
- During a multi-file cleanup, freeze all source/test editing before Vitest
  starts. Resume only after the runner terminates. Serialize mutation checks
  and restore each production file byte for byte before the next run.
- Compare coverage with an explicit, unchanged source scope; record actual
  executed cases and skips. Name-filtered feasibility runs are not proof of a
  physically pruned suite.
- React Aria's `<Popover>` sets inline `style={{ zIndex: 100000 }}` via
  `useOverlayPosition`, which overrides Tailwind `z-*` classes and paints above
  `ModalDialog` (`z-40`). Every `<Popover>` must pass an explicit inline
  `style={{ zIndex: 30 }}` (above sticky headers `z-20`, below modals `z-40`),
  and any popover that can launch or sit beneath a modal must assert that
  `Number(popover.style.zIndex) < 40`.
- Never infer a `<Popover>`'s `triggerRef` anchor from `document.activeElement`
  (in Firefox/Zen or during focus transitions, `activeElement` can be
  `document.body`, pinning the popover to the top-left corner). Pass
  `event.currentTarget` explicitly from the trigger handler, and verify popover
  placement, scrolling, and modal stacking in real Chromium when changing
  floating overlays.
