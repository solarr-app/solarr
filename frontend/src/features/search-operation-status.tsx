import { Link } from '@tanstack/react-router'
import { useEffect, useEffectEvent, useLayoutEffect, useRef, useState, type RefObject } from 'react'

import { useCancelSearchOperation } from '../api/mutations'
import { usePermission } from '../shell/permissions'
import { useSubmittedSearches } from '../api/submitted-searches'
import { searchOperationActive, type SearchOperation } from '../api/reads'
import type { MessageKey } from '../i18n/catalog'
import { useTranslate, type Translate } from '../i18n/i18n-context'
import { acquisitionSearchDefaults } from '../routing/state'
import { Button, Panel, StatusPill, type StatusTone } from '../ui'
import { WriteState } from './write-state'
import { itemSubject } from './subject'

/**
 * How long a finished search stays in view, in milliseconds. These follow
 * Sonarr's command messages (`frontend/src/Store/Actions/commandActions.js`,
 * `showCommandMessage`, develop, verified 2026-09-26): a completed command
 * hides after 4 s and a failed manually triggered one after 10 s. Every search
 * this panel reports was started by a person, so every failure-type outcome
 * takes the longer time.
 */
export const SEARCH_OUTCOME_VISIBLE_MS = {
  failure: 10_000,
  success: 4_000,
} as const

/** How many searches are listed before the rest are counted. */
export const MAX_SEARCH_ROWS = 4

type SearchOutcome = SearchOperation['outcome']

/**
 * Each way a search ends, named and toned for the person who started it.
 * Records over the host's outcomes, so one it adds fails the type check here. A page
   still open across an upgrade can meet one it was built
 * without; that one reads as a plain "finished" failure (`outcomeOf`).
 */
const outcomeLabelKey: Readonly<Record<SearchOutcome, MessageKey>> = {
  cancelled: 'searchOperation.outcome.cancelled',
  download_already_started: 'searchOperation.outcome.downloadAlreadyStarted',
  failed: 'searchOperation.outcome.failed',
  interrupted: 'searchOperation.outcome.interrupted',
  no_result: 'searchOperation.outcome.noResult',
  // A job that ended while its search never recorded how; restart recovery
  // settles it.
  pending: 'searchOperation.outcome.finished',
  reused: 'searchOperation.outcome.reused',
  started: 'searchOperation.outcome.completed',
  timeout: 'searchOperation.outcome.timeout',
  uncertain: 'searchOperation.outcome.uncertain',
}

const outcomeTone: Readonly<Record<SearchOutcome, StatusTone>> = {
  cancelled: 'attention',
  download_already_started: 'ok',
  failed: 'critical',
  interrupted: 'critical',
  no_result: 'attention',
  pending: 'critical',
  reused: 'ok',
  started: 'ok',
  timeout: 'critical',
  uncertain: 'critical',
}

export type SearchOperationStatusProps = {
  error: unknown
  isPending: boolean
  operations: readonly SearchOperation[]
  onRetry: () => void
  /**
   * Placed beside the thing it reports on, under another status that already
   * answers for the read itself: rows only, and nothing at all without any.
   */
  isInline?: boolean
}

/** Active operations block only another automatic search whose item scope overlaps. */
export function operationOverlaps(
  operation: SearchOperation,
  target: string,
  items: readonly string[],
): boolean {
  return (
    searchOperationActive(operation) &&
    operation.target === target &&
    operation.items.some((item) => items.includes(item))
  )
}

function operationLabel(t: Translate, operation: SearchOperation): string {
  if (searchOperationActive(operation)) {
    if (operation.cancelRequested) return t('searchOperation.state.finishing')
    return t(
      operation.state === 'queued'
        ? 'searchOperation.state.queued'
        : 'searchOperation.state.running',
    )
  }
  const outcome = outcomeOf(operation)
  return outcome === undefined ? t('searchOperation.outcome.finished') : t(outcomeLabelKey[outcome])
}

/** The operation's outcome, unless it is one this page was built without. */
function outcomeOf(operation: SearchOperation): SearchOutcome | undefined {
  return Object.hasOwn(outcomeTone, operation.outcome) ? operation.outcome : undefined
}

function operationTone(operation: SearchOperation): StatusTone {
  if (searchOperationActive(operation)) return 'active'
  const outcome = outcomeOf(operation)
  return outcome === undefined ? 'critical' : outcomeTone[outcome]
}

/** The operation named by its title and items as the host names them. */
function subjectOf(t: Translate, operation: SearchOperation): string {
  return itemSubject(operation.title ?? t('searchOperation.unlistedTitle'), operation.itemSummary)
}

/**
 * What this mounted view has learned from fresh host reads.
 *
 * A finished operation is shown only when this view watched it finish: it was
 * read as active, it first appeared after this view's baseline read, or it was
 * submitted while this view was open, however soon it finished. The
 * baseline is the first fresh read after a pending one (mount, reload or a new
 * query scope), so outcomes that were already history then never return.
 */
type Tracker = {
  fresh: boolean
  seen: ReadonlySet<string>
  active: ReadonlySet<string>
  finished: ReadonlyMap<string, SearchOperation>
  closed: ReadonlySet<string>
}

const initialTracker: Tracker = {
  active: new Set(),
  closed: new Set(),
  finished: new Map(),
  fresh: false,
  seen: new Set(),
}

/**
 * Idempotent: observing the same read twice returns the same tracker.
 *
 * `pending` (mount, reload, a new query scope) starts a new baseline; a failed
 * refresh does not, since the view and its scope are unchanged.
 */
function observe(
  tracker: Tracker,
  operations: readonly SearchOperation[],
  read: 'pending' | 'failed' | 'fresh',
  submittedHere: (id: string) => boolean,
): Tracker {
  // Cached or last-known data is not evidence of what happened in this view.
  if (read === 'failed') return tracker
  if (read === 'pending') return tracker.fresh ? { ...tracker, fresh: false } : tracker
  const baseline = !tracker.fresh
  let changed = baseline
  const seen = new Set(tracker.seen)
  const active = new Set(tracker.active)
  const finished = new Map(tracker.finished)
  for (const operation of operations) {
    if (!seen.has(operation.id)) {
      seen.add(operation.id)
      changed = true
    }
    if (searchOperationActive(operation)) {
      if (!active.has(operation.id)) {
        active.add(operation.id)
        changed = true
      }
      continue
    }
    if (tracker.closed.has(operation.id)) continue
    const watched =
      active.has(operation.id) ||
      finished.has(operation.id) ||
      submittedHere(operation.id) ||
      (!baseline && !tracker.seen.has(operation.id))
    if (watched && finished.get(operation.id) !== operation) {
      finished.set(operation.id, operation)
      changed = true
    }
  }
  return changed ? { active, closed: tracker.closed, finished, fresh: true, seen } : tracker
}

const FOCUSABLE =
  'a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])'

/** The nearest focusable control after the panel, else the nearest before it. */
function neighbourOf(anchor: HTMLElement): HTMLElement | null {
  const candidates = [...document.querySelectorAll<HTMLElement>(FOCUSABLE)].filter(
    (element) =>
      !anchor.contains(element) &&
      element.closest('[inert], [aria-hidden="true"]') === null &&
      element.checkVisibility?.() !== false,
  )
  const follows = (element: HTMLElement) =>
    (anchor.compareDocumentPosition(element) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0
  return candidates.find(follows) ?? candidates.findLast((element) => !follows(element)) ?? null
}

/**
 * Host-owned automatic-search state, including stale last-known state when a
 * fresh read fails. An operation is a whole unit here: cancellation and links
 * never imply that one item can be stopped independently of its siblings.
 *
 * The panel reports work in progress. Active operations always show; a
 * finished one shows only after this view watched it finish, then leaves after
 * `SEARCH_OUTCOME_VISIBLE_MS` or when dismissed. With nothing to report the
 * panel takes no space: a first read is announced to assistive technology
 * only, and a failed read that leaves nothing to show is one compact line with
 * a retry, because automatic search stays disabled until status is confirmed.
 */
export function SearchOperationStatus({
  error,
  isInline = false,
  isPending,
  onRetry,
  operations,
}: Readonly<SearchOperationStatusProps>) {
  const t = useTranslate()
  const cancel = useCancelSearchOperation()
  // Named here: a refusal can outlive the row it was pressed in.
  const [cancelling, setCancelling] = useState<string>()
  // Cancelling is a library write (ADR-0054); every role still reads progress.
  const canCancel = usePermission('library.manage')
  const anchor = useRef<HTMLDivElement>(null)
  const rows = useRef(new Map<string, HTMLLIElement>())
  const cancelTriggers = useRef(new Map<string, HTMLButtonElement>())
  const focusNext = useRef<HTMLElement | null>(null)
  const [tracker, setTracker] = useState(initialTracker)
  const submitted = useSubmittedSearches()
  // Searches the host had already accepted when this view opened are history to it.
  const [submittedBefore] = useState(submitted)
  // The row a keyboard reader is on; it is never taken away to make room.
  const [held, setHeld] = useState<string | null>(null)

  // Adjusting state while rendering, so an outcome never flickers out for one
  // frame between the read that reports it and the tracker learning of it.
  const observed = observe(
    tracker,
    operations,
    isPending ? 'pending' : error == null ? 'fresh' : 'failed',
    (id) => submitted.has(id) && !submittedBefore.has(id),
  )
  if (observed !== tracker) setTracker(observed)

  useLayoutEffect(() => {
    const target = focusNext.current
    focusNext.current = null
    if (target?.isConnected === true) target.focus()
  })

  const activeIds = new Set(operations.filter(searchOperationActive).map(({ id }) => id))
  const all = [
    ...operations.filter(searchOperationActive),
    ...[...observed.finished.values()].filter(
      ({ id }) => !activeIds.has(id) && !observed.closed.has(id),
    ),
  ].sort((left, right) => right.created.localeCompare(left.created))
  // A title of thirty seasons is thirty searches. The ones doing something, or
  // just done, keep their rows; the line waiting behind them is counted.
  const queued = all.filter(({ state }) => state === 'queued').reverse()
  const hidden = new Set(
    all.length <= MAX_SEARCH_ROWS
      ? []
      : queued
          .slice(Math.max(0, MAX_SEARCH_ROWS - (all.length - queued.length)))
          .map(({ id }) => id)
          .filter((id) => id !== held),
  )
  const visible = all.filter(({ id }) => !hidden.has(id))

  function close(id: string) {
    const row = rows.current.get(id)
    if (row?.contains(document.activeElement) === true) {
      // Focus never falls to <body>: the next row, the previous one, or the
      // nearest control beside the panel once it has nothing left to show.
      const index = visible.findIndex((operation) => operation.id === id)
      const sibling = visible[index + 1] ?? visible[index - 1]
      focusNext.current =
        (sibling === undefined ? undefined : rows.current.get(sibling.id)) ??
        (anchor.current === null ? null : neighbourOf(anchor.current))
    }
    setTracker((current) => {
      const finished = new Map(current.finished)
      finished.delete(id)
      return { ...current, closed: new Set(current.closed).add(id), finished }
    })
  }

  const stale = isPending || error != null
  let content = null
  if (visible.length > 0) {
    const report = (
      <>
        <ul
          className="grid list-none gap-2 p-0"
          onBlur={() => setHeld(null)}
          onFocus={(event) => {
            for (const [id, row] of rows.current) if (row.contains(event.target)) setHeld(id)
          }}
        >
          {visible.map((operation) => (
            <OperationRow
              canCancel={canCancel}
              cancelPending={cancel.isPending}
              cancelTriggers={cancelTriggers}
              key={operation.id}
              onCancel={() => {
                setCancelling(subjectOf(t, operation))
                const trigger = cancelTriggers.current.get(operation.id)
                cancel.mutate(operation.id, {
                  onSuccess: () => {
                    if (trigger !== undefined && document.activeElement === trigger)
                      rows.current.get(operation.id)?.focus()
                  },
                })
              }}
              onClose={() => close(operation.id)}
              operation={operation}
              rows={rows}
              stale={stale && activeIds.has(operation.id)}
            />
          ))}
        </ul>
        {hidden.size > 0 ? (
          <p className="text-body-sm text-fg-secondary">
            {t('searchOperation.more', { count: hidden.size })}
          </p>
        ) : null}
      </>
    )
    content = isInline ? (
      <div className="mt-2 grid gap-2">{report}</div>
    ) : (
      <Panel description={t('searchOperation.navigation')} title={t('searchOperation.title')}>
        {stale ? (
          <div className="grid gap-2 rounded-sm bg-status-attention-surface p-panel">
            <p className="font-medium text-status-attention">{t('searchOperation.unavailable')}</p>
            <p className="text-body-sm text-fg-secondary" role={error == null ? 'status' : 'alert'}>
              {t(
                error == null
                  ? 'searchOperation.refreshing.description'
                  : 'searchOperation.unavailable.description',
              )}
            </p>
            {error == null ? null : (
              <Button className="justify-self-start" onPress={onRetry} variant="secondary">
                {t('state.error.retry')}
              </Button>
            )}
          </div>
        ) : null}
        {report}
      </Panel>
    )
  } else if (isInline) {
    content = null
  } else if (error != null) {
    content = (
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-body-sm text-fg-secondary" role="status">
          {t('searchOperation.unavailable')}
        </p>
        <Button onPress={onRetry} variant="ghost">
          {t('state.error.retry')}
        </Button>
      </div>
    )
  } else if (isPending) {
    content = (
      <p className="sr-only" role="status">
        {t('searchOperation.pending')}
      </p>
    )
  }

  // `contents`: the anchor keeps a stable place in the page for focus
  // restoration without adding a box (or a grid gap) when nothing shows. The
  // polite live region lives here too, mounted before any row exists, so the
  // first state and every outcome are spoken even when the panel itself has
  // only just appeared. Removed rows are not announced.
  return (
    <div className="contents" ref={anchor}>
      <div aria-live="polite" className="sr-only" data-testid="search-operation-announcer">
        {visible.map((operation) => (
          <p key={operation.id}>{`${subjectOf(t, operation)}: ${operationLabel(t, operation)}`}</p>
        ))}
      </div>
      {content}
      <WriteState
        about={cancelling}
        error={cancel.error}
        failedTitle={t('searchOperation.cancel.failed')}
        floating
        isPending={cancel.isPending}
        onDismiss={() => cancel.reset()}
        subject={t('searchOperation.cancel.subject')}
      />
    </div>
  )
}

type OperationRowProps = {
  operation: SearchOperation
  stale: boolean
  canCancel: boolean
  cancelPending: boolean
  onCancel: () => void
  onClose: () => void
  rows: RefObject<Map<string, HTMLLIElement>>
  cancelTriggers: RefObject<Map<string, HTMLButtonElement>>
}

function OperationRow({
  canCancel,
  cancelPending,
  cancelTriggers,
  onCancel,
  onClose,
  operation,
  rows,
  stale,
}: Readonly<OperationRowProps>) {
  const t = useTranslate()
  const [hovered, setHovered] = useState(false)
  const [focused, setFocused] = useState(false)
  const active = searchOperationActive(operation)
  const visibleFor =
    operationTone(operation) === 'ok'
      ? SEARCH_OUTCOME_VISIBLE_MS.success
      : SEARCH_OUTCOME_VISIBLE_MS.failure
  const expire = useEffectEvent(onClose)

  // A reader who is on the row (pointer or keyboard) keeps it; the full time
  // starts again once they leave, so the links and Dismiss stay reachable.
  useEffect(() => {
    if (active || hovered || focused) return
    const timer = setTimeout(() => expire(), visibleFor)
    return () => clearTimeout(timer)
  }, [active, focused, hovered, visibleFor])

  const subject = subjectOf(t, operation)
  return (
    <li
      className="grid gap-1 rounded-sm border border-border bg-surface-sunken px-panel py-2"
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setFocused(false)
      }}
      onFocus={() => setFocused(true)}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      ref={(node) => {
        if (node === null) rows.current.delete(operation.id)
        else rows.current.set(operation.id, node)
      }}
      tabIndex={-1}
    >
      {stale ? (
        <p className="text-label text-fg-secondary">{t('searchOperation.lastKnown')}</p>
      ) : null}
      {/* One line where it fits: a title can have several searches at once. */}
      <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
        <p className="min-w-0 flex-1 basis-48 break-words text-body text-fg">{subject}</p>
        <StatusPill tone={operationTone(operation)}>{operationLabel(t, operation)}</StatusPill>
        {operation.acquisition === null ? null : (
          <Link
            className="text-body-sm text-accent underline"
            search={acquisitionSearchDefaults}
            to="/queue"
          >
            {t('searchOperation.download')}
          </Link>
        )}
        {operation.lateAcquisition === null ? null : (
          <Link
            className="text-body-sm text-accent underline"
            search={acquisitionSearchDefaults}
            to="/queue"
          >
            {t('searchOperation.download.late')}
          </Link>
        )}
        {/* Cancel and Dismiss share one slot, so React keeps the same button
            element when a search finishes: focus on Cancel stays in the row
            as Dismiss instead of falling to <body>. Keep them unkeyed. */}
        {active ? (
          canCancel ? (
            <Button
              isDisabled={operation.cancelRequested}
              isPending={cancelPending}
              onPress={onCancel}
              ref={(node) => {
                if (node === null) cancelTriggers.current.delete(operation.id)
                else cancelTriggers.current.set(operation.id, node)
              }}
              variant="ghost"
            >
              {t(
                operation.cancelRequested
                  ? 'searchOperation.cancel.requested'
                  : 'searchOperation.cancel',
              )}
            </Button>
          ) : null
        ) : (
          <Button
            aria-label={t('searchOperation.dismiss', { subject })}
            onPress={onClose}
            variant="ghost"
          >
            {t('action.dismiss')}
          </Button>
        )}
      </div>
      {/* Nothing moves while it waits. */}
      {active && operation.state !== 'queued' ? (
        <progress
          aria-label={t('searchOperation.progress', { subject })}
          className="h-1.5 w-full accent-accent"
        />
      ) : null}
      {operation.message === '' ? null : (
        <p className="text-body-sm text-fg-secondary">{operation.message}</p>
      )}
    </li>
  )
}
