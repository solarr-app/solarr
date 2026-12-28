import { useState, type ReactNode } from 'react'

import { useImportAcquisition, useRemoveAcquisition, useRetryAcquisition } from '../api/mutations'
import { importWaits, type BlockResult, type QueueRow } from '../api/reads'
import { blockNeedsReading, BlockReceipt, BlockRelease } from './block-release'
import { SeedingNote, SeedingWarning } from './seeding-warning'
import { ReleaseSearchDialog } from './release-candidates'
import { WriteState } from './write-state'
import { itemSubject } from './subject'
import { stateLabel } from '../i18n/host-words'
import { useTranslate, type Translate } from '../i18n/i18n-context'
import { useFailureMessage } from '../shell/permissions'
import {
  Button,
  Checkbox,
  ConfirmAction,
  RowActions,
  SelectionToolbar,
  type RowAction,
} from '../ui'

/**
 * What a person can do to one queue entry.
 *
 * Import, retry and remove are the three answers to "this is not finishing",
 * and each is one native write with its own announced pending, error and
 * success state. Import is retried by the client because the host's import is
 * idempotent; the other two are not, for the reasons recorded in
 * `api/mutations.ts`.
 */
/**
 * How a queue entry is named in its controls and results: its title
 * and items, as the row shows them. The acquisition number is the host's.
 */
export function queueSubject(t: Translate, row: QueueRow): string {
  return itemSubject(row.title || row.releaseTitle || t('queue.unknownTitle'), row.itemSummary)
}

/**
 * What one row write did, held by the page so it outlives the row.
 *
 * An import moves its entry out of the default view on the next poll, and a
 * removal deletes it; a result rendered inside the row vanished with it
 * The page keeps one notice per entry and write, named by
 * title, and floats it until it passes or is dismissed.
 */
export type QueueNotice = {
  /** The acquisition and the write, so a repeat replaces its earlier notice. */
  key: string
  title: string
  failedTitle: string
  error: unknown
  outcome: ReactNode
  /** The outcome names something that did not happen. */
  needsReading: boolean
}

export type QueueActionsProps = {
  row: QueueRow
  onNotice: (notice: QueueNotice) => void
}

export function QueueActions({ onNotice, row }: QueueActionsProps) {
  const t = useTranslate()
  const runImport = useImportAcquisition()
  const retry = useRetryAcquisition()
  const removal = useRemoveAcquisition()
  const [deleteData, setDeleteData] = useState(false)
  // Which overflow dialog is open: the menu only opens it, and the dialog
  // names the entry before anything is written.
  const [asking, setAsking] = useState<'remove' | 'block' | 'search' | null>(null)
  const [blocking, setBlocking] = useState(false)
  const busy = runImport.isPending || retry.isPending || removal.isPending || blocking
  // What an entry can still be asked to do depends on where it got to: only a
  // grabbed transfer has anything to import, and an imported one has nothing
  // to attempt again. Offering either would be a control whose only possible
  // answer is the host's refusal.
  const importable = row.state === 'grabbed'
  // Downloading the same thing again cannot help an import that is waiting.
  const waiting = importWaits(row)
  const retryable = row.state !== 'imported' && !waiting
  // A search that refused every release can still be answered by hand: the
  // same items, where any refused release can be grabbed.
  const searchable = row.rejections.length > 0 && row.title !== null
  const title = queueSubject(t, row)

  // `mutateAsync`, not per-call callbacks: those are dropped once the row
  // unmounts, which is exactly when an import or removal finishes.
  function report<T>(
    write: string,
    failedTitle: string,
    settled: Promise<T>,
    outcome: (value: T) => ReactNode,
    needsReading: (value: T) => boolean,
  ): void {
    const key = `${row.id}:${write}`
    settled.then(
      (value) =>
        onNotice({
          error: null,
          failedTitle,
          key,
          needsReading: needsReading(value),
          outcome: outcome(value),
          title,
        }),
      (error: unknown) =>
        onNotice({ error, failedTitle, key, needsReading: true, outcome: null, title }),
    )
  }

  function runImportNow(): void {
    report(
      'import',
      t('queue.import.failed'),
      runImport.mutateAsync(row.id),
      (imported) => (
        <p className="text-body text-fg">
          {t('queue.import.outcome', {
            message: imported.message,
            state: stateLabel(t, imported.state),
          })}
        </p>
      ),
      (imported) =>
        // An import that placed its video can still have left something behind, said
        // only in the host's message after this one.
        imported.state !== 'imported' || imported.message !== 'import complete',
    )
  }

  function retryNow(): void {
    report(
      'retry',
      t('queue.retry.failed'),
      retry.mutateAsync(row.id),
      (retried) => (
        <p className="text-body text-fg">
          {t('queue.retry.outcome', { state: stateLabel(t, retried.state) })}
        </p>
      ),
      (retried) => retried.state === 'failed',
    )
  }

  function removeNow(): void {
    report(
      'remove',
      t('queue.remove.failed'),
      removal.mutateAsync({ acquisition: row.id, deleteData }),
      (removed) => (
        <div className="grid gap-1">
          <p className="text-body text-fg">
            {t(removed.deletedData ? 'queue.removed.withData' : 'queue.removed', { title })}
          </p>
          {removed.detached.length === 0 ? null : (
            // Removed, and the client could not be told: two different
            // outcomes, so the second one says what it could not do.
            <p className="text-body-sm text-status-attention">
              {t('queue.removed.detached', { reason: removed.detached })}
            </p>
          )}
          {removed.leftBehind.length === 0 ? null : (
            <p className="text-body-sm text-status-attention">
              {t('queue.removed.leftBehind', { reason: removed.leftBehind })}
            </p>
          )}
        </div>
      ),
      (removed) => removed.detached.length > 0 || removed.leftBehind.length > 0,
    )
  }

  // The row's one visible action is the next step its state asks for: a
  // grabbed transfer can be imported now, a failed one tried again. An
  // imported entry has neither, so it shows only the overflow.
  const primary = importable
    ? {
        accessibleLabel: t(waiting ? 'queue.importAgain.label' : 'queue.import.label', { title }),
        icon: waiting ? ('retry' as const) : ('import' as const),
        id: 'import',
        isDisabled: busy,
        label: t(waiting ? 'queue.importAgain' : 'queue.import'),
        onAction: runImportNow,
      }
    : row.state === 'failed'
      ? {
          accessibleLabel: t('queue.retry.label', { title }),
          icon: 'retry' as const,
          id: 'retry',
          isDisabled: busy,
          label: t('queue.retry'),
          onAction: retryNow,
        }
      : undefined
  const more: RowAction[] = [
    ...(searchable
      ? [
          {
            icon: 'search' as const,
            id: 'search',
            label: t('target.manualSearch'),
            onAction: () => setAsking('search'),
          },
        ]
      : []),
    ...(retryable && primary?.id !== 'retry'
      ? [
          {
            icon: 'retry' as const,
            id: 'retry',
            isDisabled: busy,
            label: t('queue.retry'),
            onAction: retryNow,
          },
        ]
      : []),
    ...(row.releaseTitle === null
      ? []
      : [
          {
            icon: 'block' as const,
            id: 'block',
            isDisabled: busy,
            label: t('block.action'),
            onAction: () => setAsking('block'),
          },
        ]),
    {
      icon: 'remove',
      id: 'remove',
      isDisabled: busy,
      label: t('queue.remove'),
      onAction: () => {
        setDeleteData(false)
        setAsking('remove')
      },
      tone: 'critical',
    },
  ]

  // The acquisition id rides on a data attribute, never in text or a name, so browser
  // checks can still find one row among same-titled ones.
  return (
    <div className="grid gap-2" data-acquisition={row.id}>
      <RowActions
        more={{
          actions: more,
          label: t('row.more.label', { subject: title }),
          tooltip: t('row.more'),
        }}
        primary={primary}
      />
      <ConfirmAction
        confirmLabel={t('queue.remove.confirm')}
        isOpen={asking === 'remove'}
        isPending={busy}
        onConfirm={removeNow}
        onOpenChange={(open) => {
          setDeleteData(false)
          setAsking(open ? 'remove' : null)
        }}
        question={t(deleteData ? 'queue.remove.question.withData' : 'queue.remove.question', {
          title,
        })}
        tone="critical"
      >
        <Checkbox
          isSelected={deleteData}
          label={t('queue.remove.deleteData')}
          onChange={setDeleteData}
        />
        {deleteData ? null : (
          <p className="text-body-sm text-fg-secondary">{t('queue.remove.keepsData')}</p>
        )}
        {deleteData && row.state !== 'grabbed' && row.downloadClient !== null ? (
          <SeedingWarning acquisitionId={row.id} failed={row.state === 'failed'} />
        ) : null}
      </ConfirmAction>
      {searchable && row.title !== null ? (
        <ReleaseSearchDialog
          detail={{ key: row.key, owner: row.owner, target: row.target, title: row.title }}
          isOpen={asking === 'search'}
          items={row.items}
          linksToDownloads={false}
          onOpenChange={(open) => setAsking(open ? 'search' : null)}
          subject={title}
        />
      ) : null}
      {row.releaseTitle === null ? null : (
        <BlockRelease
          canRemove
          isOpen={asking === 'block'}
          onOpenChange={(open) => setAsking(open ? 'block' : null)}
          onPendingChange={setBlocking}
          onOutcome={(error, result) =>
            onNotice({
              error,
              failedTitle: t('block.failed'),
              key: `${row.id}:block`,
              needsReading: result === null || blockNeedsReading(result),
              outcome: result === null ? null : <BlockReceipt result={result} />,
              title,
            })
          }
          subjects={[{ id: row.id, label: row.releaseTitle, state: row.state }]}
        />
      )}
      {/* Only the pending state lives in the row: what a write did is the
        page's to show (onNotice), because a finished import leaves the
        default view and takes the row with it. */}
      <WriteState
        error={null}
        failedTitle={t('queue.import.failed')}
        floating
        isPending={runImport.isPending}
        onDismiss={() => runImport.reset()}
        subject={t('queue.import.subject')}
      />
      <WriteState
        error={null}
        failedTitle={t('queue.retry.failed')}
        floating
        isPending={retry.isPending}
        onDismiss={() => retry.reset()}
        subject={t('queue.retry.subject')}
      />
      <WriteState
        error={null}
        failedTitle={t('queue.remove.failed')}
        floating
        isPending={removal.isPending}
        onDismiss={() => removal.reset()}
        subject={t('queue.remove.subject')}
      />
    </div>
  )
}

export type QueueSelectionProps = {
  /**
   * The chosen entries as the live queue currently states them.
   *
   * Derived from the page the host just answered rather than remembered, so an
   * entry that finished or was cleared elsewhere is gone from the selection by
   * the next poll instead of becoming an id this panel would ask the host to
   * remove a second time.
   */
  selection: readonly QueueRow[]
  onClear: () => void
}

/** One entry's own answer to being cleared, kept so every one is reported. */
type Removal = {
  id: string
  /** The entry as the selection named it. */
  title: string
  detached: string
  leftBehind: string
  error: string | null
}

/**
 * Clearing the entries a person picked, one host write per entry.
 *
 * It is deliberately not one request: the host has no bulk removal, and
 * inventing one in the browser by stopping at the first refusal would leave a
 * person with half a queue cleared and no record of which half. Every entry is
 * asked separately and every entry is reported, applied or not, in the same
 * named-review shape the library bulk edit uses (ADR-0039 decision 7).
 *
 * The destructive control is structurally apart from the benign ones: the
 * selection boxes and the filters are on the table above, and this is its own
 * critical-toned region whose confirmation names the entries by title before
 * anything is sent. "And delete the downloaded data" is asked once for the
 * whole selection and starts off, because it is the one choice here that
 * cannot be undone by a re-search.
 */
export function QueueSelection({ onClear, selection }: QueueSelectionProps) {
  const t = useTranslate()
  const removal = useRemoveAcquisition()
  const failure = useFailureMessage()
  const [deleteData, setDeleteData] = useState(false)
  const [running, setRunning] = useState(false)
  const [blocking, setBlocking] = useState(false)
  const [outcomes, setOutcomes] = useState<readonly Removal[] | null>(null)
  const [blockOutcome, setBlockOutcome] = useState<{
    error: unknown
    result: BlockResult | null
  } | null>(null)
  const busy = running || blocking

  async function removeEvery(rows: readonly QueueRow[], andData: boolean): Promise<void> {
    setOutcomes(null)
    setBlockOutcome(null)
    setRunning(true)
    // The run holds its own rows, so the reader can choose the next ones now.
    onClear()
    const results: Removal[] = []
    for (const row of rows) {
      try {
        // Sequential: two removals racing through the host's write coordinator
        // report in an order nobody chose, and this list is read as the record
        // of what happened to the selection.
        const removed = await removal.mutateAsync({ acquisition: row.id, deleteData: andData })
        results.push({
          detached: removed.detached,
          leftBehind: removed.leftBehind,
          error: null,
          id: row.id,
          title: queueSubject(t, row),
        })
      } catch (error) {
        // A refusal ends this entry, not the selection: the other thirty-nine
        // are still worth clearing, and this one is named afterwards.
        results.push({
          detached: '',
          leftBehind: '',
          error: failure(error, t('queue.selection.unexplained')),
          id: row.id,
          title: queueSubject(t, row),
        })
      }
    }
    setRunning(false)
    setDeleteData(false)
    setOutcomes(results)
  }

  const removed =
    outcomes === null ? 0 : outcomes.filter((outcome) => outcome.error === null).length
  // Only an entry that grabbed something has a release to refuse.
  const blockable = selection.flatMap((row) =>
    row.releaseTitle === null ? [] : [{ id: row.id, label: row.releaseTitle, state: row.state }],
  )

  return (
    <>
      <SelectionToolbar active={selection.length > 0} label={t('queue.selection.title')}>
        <p aria-live="polite" className="text-body-sm text-fg-muted">
          {t('queue.selection.count', { count: selection.length })}
        </p>
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <Button isDisabled={busy} onPress={onClear} variant="ghost">
            {t('queue.selection.clear')}
          </Button>
          <ConfirmAction
            confirmLabel={t('queue.selection.confirm')}
            isPending={busy}
            label={t('queue.selection.confirm')}
            onConfirm={() => void removeEvery(selection, deleteData)}
            onOpenChange={() => setDeleteData(false)}
            question={t(
              deleteData ? 'queue.selection.question.withData' : 'queue.selection.question',
              { count: selection.length },
            )}
            tone="critical"
          >
            <ul className="grid max-h-64 list-none gap-0.5 overflow-auto p-0 text-body-sm text-fg-secondary">
              {selection.map((row) => (
                <li key={row.id}>{queueSubject(t, row)}</li>
              ))}
            </ul>
            <Checkbox
              isSelected={deleteData}
              label={t('queue.selection.deleteData')}
              onChange={setDeleteData}
            />
            {deleteData && selection.some((row) => row.state !== 'grabbed') ? (
              <SeedingNote />
            ) : null}
          </ConfirmAction>
          <BlockRelease
            canRemove
            isDisabled={running || blockable.length === 0}
            label={t('block.selection.action')}
            onOutcome={(error, result) => {
              setOutcomes(null)
              setBlockOutcome({ error, result })
            }}
            onPendingChange={setBlocking}
            subjects={blockable}
          />
        </div>
      </SelectionToolbar>
      <WriteState
        error={blockOutcome?.error ?? null}
        failedTitle={t('block.failed')}
        floating
        // Blocking says itself that it is under way.
        isPending={false}
        needsReading={blockOutcome?.result != null && blockNeedsReading(blockOutcome.result)}
        onDismiss={() => setBlockOutcome(null)}
        outcome={
          blockOutcome?.result === undefined || blockOutcome.result === null ? null : (
            <BlockReceipt result={blockOutcome.result} />
          )
        }
        subject={t('block.subject')}
      />
      <WriteState
        error={null}
        failedTitle={t('queue.selection.failed')}
        floating
        isPending={running}
        needsReading={
          outcomes?.some(
            (outcome) =>
              outcome.error !== null ||
              outcome.detached.length > 0 ||
              outcome.leftBehind.length > 0,
          ) ?? false
        }
        onDismiss={() => setOutcomes(null)}
        outcome={
          outcomes === null ? null : (
            <div className="grid gap-1">
              <p className="text-body text-fg">
                {t('queue.selection.applied', { removed, total: outcomes.length })}
              </p>
              {outcomes
                .filter((outcome) => outcome.error !== null)
                .map((outcome) => (
                  <p className="text-body-sm text-status-critical" key={outcome.id}>
                    {t('queue.selection.outcome.failed', {
                      error: outcome.error ?? '',
                      title: outcome.title,
                    })}
                  </p>
                ))}
              {outcomes
                .filter((outcome) => outcome.error === null && outcome.detached.length > 0)
                .map((outcome) => (
                  <p className="text-body-sm text-status-attention" key={outcome.id}>
                    {t('queue.selection.outcome.detached', {
                      reason: outcome.detached,
                      title: outcome.title,
                    })}
                  </p>
                ))}
              {outcomes
                .filter((outcome) => outcome.leftBehind.length > 0)
                .map((outcome) => (
                  <p className="text-body-sm text-status-attention" key={outcome.id}>
                    {t('queue.selection.outcome.leftBehind', {
                      reason: outcome.leftBehind,
                      title: outcome.title,
                    })}
                  </p>
                ))}
            </div>
          )
        }
        subject={t('queue.selection.subject')}
      />
    </>
  )
}
