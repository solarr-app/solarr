# ADR-0013: sunset the Ralph harness at the Phase 0 gate

- Status: accepted (user decision)
- Date: 2026-08-19
- Scope: Phase 0 completion, early Phase 1 execution, the agent loop runner and its
  systemd units; amends PLAN.md Phases 0–1 and immediate next steps

## Context

The Ralph harness was built for Phase 0's unusually homogeneous work: small
parser increments selected from the first unchecked item of the status log, backed
by a fixed language-neutral corpus and one global family of acceptance checks.
It accumulated useful operational behavior around dual model backends, quota
limits, logging, retries, adversarial review, blockers, workstation suspension,
and unattended scheduling.

That depth is real for its original workload, but its effective interface also
includes Phase 0 assumptions:

- task identity and routing are inferred from Markdown order and tags;
- prompts constrain work to the parser package and corpus fixtures;
- validation compares pytest failure names and applies parser-specific fixture
  rules;
- Git commits, dirty-tree state, `BLOCKED.md`, `.omc` markers, and log verdicts
  jointly encode workflow state; and
- quota pricing, sleep inhibition, and a shared developer worktree are part of
  repository automation.

Phase 1 has a different shape. Its first work is a parser-consumer tracer
bullet, followed by media-model, storage, migration, plugin, external-client,
and end-to-end acquisition slices. Their dependencies, risk, allowed writes,
and acceptance evidence are not yet known. PLAN.md deliberately derives phase
checklists from real audits rather than guessing them in advance, and ADR-0011
likewise defers a wider parser protocol until a consumer proves the need.

One non-human Phase 0 implementation item remains: target-scoped parser
context from ADR-0011. It is still a good Ralph-shaped task because the design
and contract gates are already explicit. After it lands, parser release
qualification remains: the wheel must be built, installed outside the
workspace, and exercised only through public imports. The harness being out of
unchecked work does not prove those independent exit criteria.

## Decision

### 1. Ralph may finish one final Phase 0 implementation task

ADR-0011 may be implemented with the existing Ralph harness only as one
manually started, supervised run in an automation-owned worktree and branch.
The run is limited to one implementation iteration. It must not run from the
human worktree or through the unattended timer.

If safe isolation or correct package configuration requires substantive Ralph
changes, use an ordinary supervised agent session instead. Finishing the parser
is more important than repairing a harness at the end of its intended life.

### 2. Phase 0 completion is independently qualified

After ADR-0011 is accepted, a supervised phase-exit check runs independently
of Ralph. It covers, at minimum:

- the full suite and strict corpus result;
- strict basedpyright and Ruff lint/format;
- lock verification;
- parser sdist and wheel build plus metadata inspection;
- clean installation into an isolated environment without workspace source;
  and
- a public-import smoke test that performs a neutral parse.

Only this evidence, together with the PLAN.md exit criteria, completes Phase
0. `remaining() == 0`, a clean Ralph exit, or an agent's self-reported checks
are not phase-exit evidence.

### 3. Ralph freezes at the phase gate

After Phase 0 qualifies:

- disable and remove any installed Ralph user timers and services;
- do not dispatch Phase 1 checklist work through the Ralph drivers;
- preserve the current Ralph implementation in Git without refactoring or
  deleting it yet; and
- keep `tools/extract_corpus.py` and `tools/corpus_failures.py` as supported
  parser-maintenance tools.

Freezing preserves the operational knowledge and makes reversal cheap without
presenting Ralph as an active Phase 1 interface.

### 4. Early Phase 1 work is supervised and evidence-producing

The parser-consumer tracer and subsequent initial slices run as bounded,
supervised tasks in automation-owned worktrees. Each slice states its own
acceptance commands and required evidence. Authoritative project checks and
CI, not an implementing model's report, decide whether a result is acceptable.
No workflow automatically merges to `main`, publishes an artifact, changes an
external system, or stashes a human worktree.

### 5. Future automation follows observed repetition

Reconsider repository-owned automation after 5–10 representative Phase 1
slices. A new automation ADR is justified only when evidence shows a recurring
task lifecycle, several tasks safe for unattended execution, deterministic
acceptance checks, and measurable coordination work that automation would
remove.

If the recurring lifecycle remains one task followed by process supervision,
Git checks, validation, review, and a human halt, a reduced Bash supervisor is
the smaller option. If the evidence requires dependencies, parallel worktrees,
durable resumable state, task-specific authorization or gates, or heterogeneous
recovery, prefer a typed orchestrator with thin Claude and OpenCode adapters.
Neither interface is designed before the tracer bullets provide that evidence.

## Rejected alternatives

1. **Carry Ralph unchanged into Phase 1.** Its task protocol, prompts, gates,
   and recovery semantics encode Phase 0 parser work.
2. **Delete Ralph before ADR-0011.** This discards the last task that still
   fits the implemented workflow and gains little because Git already makes a
   later deletion cheap.
3. **Simplify Ralph immediately into a generic Bash supervisor.** This is a
   plausible future result, but doing it now invests in an unproven recurring
   Phase 1 lifecycle.
4. **Replace Ralph immediately with a Python orchestrator.** Explicit state
   and worktree ownership would improve the implementation, but the task model
   would still be speculative before Phase 1 exists.
5. **Keep unattended scheduling while observing Phase 1.** A live timer can
   select newly added checklist work before its autonomy and acceptance rules
   are understood; observation must be deliberate, not accidental execution.

## Consequences and acceptance gates

- Phase 0 retains the last useful Ralph-shaped run without making sunk tooling
  dictate Phase 1 architecture.
- Initial Phase 1 progress is deliberately supervised and may have lower
  unattended throughput.
- Worktree isolation replaces automatic stashing as the ownership model for
  agent changes.
- The project avoids maintaining an automation platform before the core engine
  has demonstrated stable task shapes.
- Ralph remains recoverable from Git for parser maintenance or comparison, but
  any reactivation or replacement requires new evidence and a new ADR.
- Phase 0 cannot be marked complete until the independent release
  qualification was recorded.
- Before the first Phase 1 slice, installed Ralph timers and services must be
  confirmed disabled or absent.
