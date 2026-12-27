import { useQuery } from '@tanstack/react-query'
import { useRef, useState } from 'react'

import {
  unusedDownloadsQuery,
  useRemoveUnusedDownloads,
  type DownloadRemoval,
  type UnusedDownload,
  type UnusedDownloads,
} from '../api/unused-downloads'
import { useI18n, useTranslate, type Translate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import {
  Button,
  Checkbox,
  ConfirmAction,
  DataTable,
  EmptyState,
  Panel,
  RowActions,
  SelectionToolbar,
  StatusLabel,
  useHeldRowFocus,
  type Column,
} from '../ui'
import { ReadState } from './read-state'
import { SeedingNote } from './seeding-warning'
import { WriteState } from './write-state'

/**
 * Finished downloads in each client's own category that no library file uses
 * (ADR-0071 Decision 6): releases an upgrade replaced or a block rejected,
 * copied imports, or downloads Solarr never imported. Removing one deletes its
 * data and gives the space back. Read on demand, not polled: each read asks
 * every client and looks at every library file on disk.
 */
export function UnusedDownloadsPage() {
  const t = useTranslate()
  const query = useQuery(unusedDownloadsQuery())
  const region = useRef<HTMLDivElement>(null)
  const held = useHeldRowFocus(region)
  return (
    <div className="contents" ref={region} {...held}>
      <Panel
        description={t('unusedDownloads.description')}
        title={t('unusedDownloads.title')}
        titleHidden
      >
        <ReadState
          data={query.data}
          error={query.error}
          isPending={query.isPending}
          onRetry={() => void query.refetch()}
          pending="rows"
          subject={t('unusedDownloads.pending')}
        >
          {(listing) => <Listing listing={listing} />}
        </ReadState>
      </Panel>
    </div>
  )
}

function Listing({ listing }: Readonly<{ listing: UnusedDownloads }>) {
  const t = useTranslate()
  const { formatFileSize, formatNumber } = useI18n()
  const removal = useRemoveUnusedDownloads()
  // Removing is a library write; a role without it reads the list only.
  const canManage = usePermission('library.manage')
  const [chosen, setChosen] = useState<ReadonlySet<string>>(new Set())
  const [outcomes, setOutcomes] = useState<readonly DownloadRemoval[] | null>(null)
  const rows = listing.downloads
  // Resolved against the list the host last answered, so a download removed
  // elsewhere leaves the selection instead of being asked for twice.
  const selection = rows.filter((row) => chosen.has(row.id))
  const names = new Map(rows.map((row) => [row.id, label(row)]))

  function run(downloads: readonly UnusedDownload[]): void {
    setOutcomes(null)
    removal.mutate(downloads, {
      onSuccess: (answer) => {
        setOutcomes(answer)
        setChosen(new Set())
      },
    })
  }

  return (
    <>
      {listing.unlisted.length === 0 ? null : (
        <ul className="grid list-none gap-1 p-0" data-testid="unlisted-clients">
          {listing.unlisted.map((client) => (
            <li className="text-body-sm text-status-attention" key={client.client}>
              {t('unusedDownloads.unlisted', { client: client.clientName, reason: client.reason })}
            </li>
          ))}
        </ul>
      )}
      <WriteState
        error={removal.error}
        failedTitle={t('unusedDownloads.remove.failed')}
        floating
        isPending={removal.isPending}
        needsReading={outcomes?.some((outcome) => !outcome.removed) ?? false}
        onDismiss={() => {
          removal.reset()
          setOutcomes(null)
        }}
        outcome={outcomes === null ? null : <Receipt names={names} outcomes={outcomes} t={t} />}
        subject={t('unusedDownloads.remove.subject')}
      />
      {rows.length === 0 ? (
        <EmptyState title={t('unusedDownloads.empty')} />
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p aria-live="polite" className="tabular-nums text-body-sm text-fg-muted">
              {t('unusedDownloads.total', { count: rows.length })}
            </p>
            {canManage ? (
              <Checkbox
                isSelected={selection.length === rows.length}
                label={t('unusedDownloads.selection.selectAll')}
                onChange={(select) => setChosen(new Set(select ? rows.map((row) => row.id) : []))}
              />
            ) : null}
          </div>
          {canManage ? (
            <SelectionToolbar
              active={selection.length > 0}
              label={t('unusedDownloads.selection.title')}
            >
              <p aria-live="polite" className="text-body-sm text-fg-muted">
                {t('unusedDownloads.selection.count', { count: selection.length })}
              </p>
              <div className="flex min-w-0 flex-wrap items-center gap-2">
                <Button
                  isDisabled={removal.isPending}
                  onPress={() => setChosen(new Set())}
                  variant="ghost"
                >
                  {t('unusedDownloads.selection.clear')}
                </Button>
                <ConfirmAction
                  confirmLabel={t('unusedDownloads.remove.confirm')}
                  isPending={removal.isPending}
                  label={t('unusedDownloads.selection.remove')}
                  onConfirm={() => run(selection)}
                  question={t('unusedDownloads.selection.question', { count: selection.length })}
                  tone="critical"
                >
                  <ul className="grid max-h-64 list-none gap-0.5 overflow-auto p-0 text-body-sm text-fg-secondary">
                    {selection.map((row) => (
                      <li className="break-all font-mono" key={row.id}>
                        {label(row)}
                      </li>
                    ))}
                  </ul>
                  {selection.some((row) => row.seedGoalMet !== true) ? <SeedingNote /> : null}
                </ConfirmAction>
              </div>
            </SelectionToolbar>
          ) : null}
          <DataTable
            caption={t('unusedDownloads.caption')}
            columns={(
              [
                {
                  cell: (row: UnusedDownload) => (
                    <Checkbox
                      isSelected={chosen.has(row.id)}
                      label={t('unusedDownloads.selection.select', { name: label(row) })}
                      labelHidden
                      onChange={(select) => setChosen(toggle(chosen, row.id, select))}
                    />
                  ),
                  header: t('unusedDownloads.column.select'),
                  id: 'select',
                  mobilePriority: 'primary',
                  role: 'selection',
                },
                {
                  cell: (row: UnusedDownload) => (
                    <div className="grid min-w-48 max-w-96 gap-0.5">
                      <span className="font-mono text-body-sm text-fg [overflow-wrap:anywhere]">
                        {label(row)}
                      </span>
                      <span className="text-body-sm text-fg-muted">{row.clientName}</span>
                    </div>
                  ),
                  header: t('unusedDownloads.column.download'),
                  id: 'download',
                  mobilePriority: 'primary',
                },
                {
                  cell: (row: UnusedDownload) => (
                    <span className="font-mono tabular-nums">
                      {row.size === null ? t('download.unknown') : formatFileSize(row.size)}
                    </span>
                  ),
                  header: t('unusedDownloads.column.size'),
                  id: 'size',
                },
                {
                  cell: (row: UnusedDownload) => (
                    <span className="tabular-nums">
                      {row.ratio === null
                        ? t('download.unknown')
                        : formatNumber(row.ratio, { maximumFractionDigits: 2 })}
                    </span>
                  ),
                  header: t('unusedDownloads.column.ratio'),
                  id: 'ratio',
                },
                {
                  cell: (row: UnusedDownload) => <Seeding goal={row.seedGoalMet} />,
                  header: t('unusedDownloads.column.seeding'),
                  id: 'seeding',
                  mobilePriority: 'primary',
                },
                {
                  cell: (row: UnusedDownload) => (
                    <RowActions>
                      <ConfirmAction
                        confirmLabel={t('unusedDownloads.remove.confirm')}
                        isPending={removal.isPending}
                        label={t('unusedDownloads.remove')}
                        onConfirm={() => run([row])}
                        question={t('unusedDownloads.remove.question', { name: label(row) })}
                        tone="critical"
                        triggerLabel={t('unusedDownloads.remove.label', { name: label(row) })}
                      >
                        {row.seedGoalMet === true ? null : (
                          <p className="text-body-sm text-status-attention">
                            {t(row.seedGoalMet === false ? 'seeding.notMet' : 'seeding.unknown')}
                          </p>
                        )}
                      </ConfirmAction>
                    </RowActions>
                  ),
                  header: t('unusedDownloads.column.actions'),
                  id: 'actions',
                  mobilePriority: 'primary',
                  role: 'actions',
                },
              ] satisfies readonly Column<UnusedDownload>[]
            ).filter((column) => canManage || (column.id !== 'select' && column.id !== 'actions'))}
            data-testid="unused-download-rows"
            isRowSelected={(row: UnusedDownload) => chosen.has(row.id)}
            rowKey={(row) => row.id}
            rows={rows}
          />
        </>
      )}
    </>
  )
}

function Seeding({ goal }: Readonly<{ goal: boolean | null }>) {
  const t = useTranslate()
  if (goal === true) return <StatusLabel tone="ok">{t('unusedDownloads.seeding.done')}</StatusLabel>
  if (goal === false) {
    return <StatusLabel tone="attention">{t('unusedDownloads.seeding.active')}</StatusLabel>
  }
  return <span className="text-fg-muted">{t('download.unknown')}</span>
}

function Receipt({
  names,
  outcomes,
  t,
}: Readonly<{
  names: ReadonlyMap<string, string>
  outcomes: readonly DownloadRemoval[]
  t: Translate
}>) {
  const removed = outcomes.filter((outcome) => outcome.removed).length
  return (
    <div className="grid gap-1">
      <p className="text-body text-fg">
        {t('unusedDownloads.remove.outcome', { removed, total: outcomes.length })}
      </p>
      {outcomes
        .filter((outcome) => !outcome.removed)
        .map((outcome) => (
          <p className="text-body-sm text-status-critical" key={outcome.id}>
            {t('unusedDownloads.remove.left', {
              name: names.get(outcome.id) ?? outcome.id,
              reason: outcome.error ?? '',
            })}
          </p>
        ))}
    </div>
  )
}

function label(row: UnusedDownload): string {
  return row.name ?? row.handle
}

function toggle(chosen: ReadonlySet<string>, id: string, select: boolean): ReadonlySet<string> {
  const next = new Set(chosen)
  if (select) next.add(id)
  else next.delete(id)
  return next
}
