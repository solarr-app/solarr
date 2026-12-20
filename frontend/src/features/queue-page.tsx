import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useRef, useState } from 'react'

import { queueQuery } from '../api/queries'
import { importWaits, type PageEnvelope, type QueueRow } from '../api/reads'
import { FilterBar, StateFilter, TitleFilter, namedByRows, anyState, queueStates } from './filters'
import { DownloadDetails, RejectionSummary } from './download-details'
import { DownloadTransfer } from './download-transfer'
import { QueueActions, QueueSelection, queueSubject, type QueueNotice } from './queue-actions'
import { useQueueNotices } from './queue-notices'
import { WriteState } from './write-state'
import { useQualityName } from './quality-name'
import { ReadState } from './read-state'
import { ReleaseName } from './release-name'
import { useResponsivePaging } from './responsive-paging'
import { stateLabel, stateTone } from '../i18n/host-words'
import { useI18n, useTranslate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import {
  acquisitionSearchDefaults,
  librarySearchDefaults,
  type AcquisitionSearch,
} from '../routing/state'
import {
  Button,
  Checkbox,
  DataTable,
  EmptyState,
  Fact,
  FactLine,
  LongText,
  Pager,
  Panel,
  StatusPill,
  type Column,
  useHeldRowFocus,
  type PagerSize,
} from '../ui'

/**
 * The durable queue, newest first.
 *
 * It is one activity stream over both media types, and it is the read that is
 * never considered fresh — a person watching a download expects the page to
 * reflect the host, not a cache decision.
 *
 * It is also where an acquisition is recovered. A failed entry carries the
 * host's message and every release it refused, and the same row can import,
 * retry or be cleared — so diagnosing a failure and acting on it are one
 * screen rather than a read here and a command elsewhere.
 */
export type QueuePageProps = {
  search: AcquisitionSearch
  onSearch: (next: Partial<AcquisitionSearch>) => void
}

export function QueuePage({ onSearch, search }: QueuePageProps) {
  const t = useTranslate()
  const update = onSearch
  const paging = useResponsivePaging(search.page, (page) => update({ page }), 'queue')
  const query = useQuery(
    queueQuery({
      page: paging.page,
      pageSize: paging.pageSize,
      states: queueStates(search.state),
      current: search.state === undefined,
      target: search.target,
    }),
  )
  // Ids, not rows: the queue is the one read that is never fresh, so what a
  // person picked is resolved against the page the host last answered every
  // time it is drawn. An entry that imported, failed or was cleared from
  // another tab leaves the selection with it, and no write is ever addressed
  // to an id the host has stopped listing.
  const [chosen, setChosen] = useState<ReadonlySet<string>>(new Set())
  const { dismiss, notice, notices } = useQueueNotices()
  const rowsRegion = useRef<HTMLDivElement>(null)
  const held = useHeldRowFocus(rowsRegion)

  return (
    <Panel description={t('queue.description')} title={t('queue.title')} titleHidden>
      <FilterBar
        chips={
          search.target === undefined ? null : (
            <TitleFilter
              named={namedByRows(query.data?.items)}
              onClear={() => update({ target: undefined })}
              target={search.target}
            />
          )
        }
      >
        <StateFilter onChange={(state) => update({ state })} value={search.state} />
      </FilterBar>
      {notices.length === 0 ? null : (
        <div className="grid gap-2" data-testid="queue-notices">
          {notices.map((item) => (
            <div className="grid gap-1" key={item.key}>
              <WriteState
                error={item.error}
                failedTitle={t('queue.notice.failed', {
                  failed: item.failedTitle,
                  title: item.title,
                })}
                isPending={false}
                onDismiss={() => dismiss(item.key)}
                outcome={
                  item.outcome === null ? null : (
                    <>
                      <p className="text-body-sm font-medium text-fg">{item.title}</p>
                      {item.outcome}
                    </>
                  )
                }
                subject={item.title}
              />
              {item.outcome === null ? null : (
                <Button
                  aria-label={t('queue.notice.dismiss', { title: item.title })}
                  className="justify-self-start"
                  onPress={() => dismiss(item.key)}
                  variant="ghost"
                >
                  {t('action.dismiss')}
                </Button>
              )}
            </div>
          ))}
        </div>
      )}
      <div className="grid gap-3" ref={rowsRegion} {...held}>
        <ReadState
          data={query.data}
          error={query.error}
          isPending={query.isPending}
          onRetry={() => void query.refetch()}
          pending="rows"
          subject={t('queue.pending')}
        >
          {(page) => (
            <Rows
              chosen={chosen}
              onChosen={setChosen}
              onNotice={notice}
              onPage={(next) => update({ page: next })}
              size={paging.size}
              onState={(state) => update({ state })}
              page={page}
              state={search.state}
            />
          )}
        </ReadState>
      </div>
    </Panel>
  )
}

type RowsProps = {
  page: PageEnvelope<QueueRow>
  onPage: (page: number) => void
  /** The rows-per-page choice, where this list offers one. */
  size?: PagerSize | undefined
  chosen: ReadonlySet<string>
  onChosen: (chosen: ReadonlySet<string>) => void
  /** The chosen state filter; unset is the default view of unfinished work. */
  state: string | undefined
  onNotice: (notice: QueueNotice) => void
  onState: (state: string) => void
}

function Rows({
  chosen,
  onChosen,
  onNotice,
  onPage,
  onState,
  page,
  size,
  state,
}: Readonly<RowsProps>) {
  const t = useTranslate()
  const { formatFileSize } = useI18n()
  const qualityName = useQualityName()
  // Every queue action is a library write; a role without it reads the queue
  // and is offered neither the actions nor the selection that feeds them.
  const canManage = usePermission('library.manage')
  const canConfigure = usePermission('settings.manage')
  const selection = page.items.filter((row) => chosen.has(row.id))
  const wholePage = selection.length === page.items.length
  return (
    <>
      {page.items.length === 0 ? null : (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p aria-live="polite" className="tabular-nums text-body-sm text-fg-muted">
            {t('queue.total', { count: page.total })}
          </p>
          {canManage ? (
            <Checkbox
              isSelected={wholePage}
              label={t('queue.selection.selectAll')}
              onChange={(select) =>
                onChosen(new Set(select ? page.items.map((row) => row.id) : []))
              }
            />
          ) : null}
        </div>
      )}
      {canManage ? (
        <QueueSelection onClear={() => onChosen(new Set())} selection={selection} />
      ) : null}
      {page.items.length === 0 ? (
        // Finished imports and failures tried again since are not shown by
        // default, so an empty default view is not an empty queue: it says
        // nothing is in flight and where the rest went.
        state === undefined ? (
          <EmptyState
            action={
              <span className="flex flex-wrap gap-x-4">
                <Link
                  className="text-body-sm text-accent underline"
                  search={acquisitionSearchDefaults}
                  to="/history"
                >
                  {t('queue.empty.unfinished.history')}
                </Link>
                <button
                  className="text-body-sm text-accent underline"
                  onClick={() => onState('failed')}
                  type="button"
                >
                  {t('queue.empty.unfinished.failed')}
                </button>
              </span>
            }
            description={t('queue.empty.unfinished.description')}
            title={t('queue.empty.unfinished')}
          />
        ) : (
          <EmptyState title={t(state === anyState ? 'queue.empty' : 'queue.empty.filtered')} />
        )
      ) : (
        <>
          <DataTable
            caption={t('queue.caption')}
            isRowSelected={(row: QueueRow) => chosen.has(row.id)}
            columns={(
              [
                {
                  cell: (row: QueueRow) => (
                    <Checkbox
                      isSelected={chosen.has(row.id)}
                      label={t('queue.selection.select', { title: queueSubject(t, row) })}
                      labelHidden
                      onChange={(select) => onChosen(toggle(chosen, row.id, select))}
                    />
                  ),
                  header: t('queue.selection.column'),
                  id: 'select',
                  mobilePriority: 'primary',
                  role: 'selection',
                },
                {
                  cell: (row: QueueRow) => {
                    const title = row.title || row.releaseTitle || t('queue.unknownTitle')
                    return (
                      <div className="grid min-w-48 max-w-80 gap-0.5">
                        <Link
                          className="font-medium text-fg underline decoration-transparent hover:decoration-current"
                          params={{ key: row.key, owner: row.owner }}
                          search={librarySearchDefaults}
                          to="/library/$owner/$key"
                        >
                          {title}
                        </Link>
                        {row.releaseTitle === null ? (
                          <span className="text-body-sm text-fg-secondary">
                            {t('queue.noRelease')}
                          </span>
                        ) : (
                          <span className="font-mono text-body-sm text-fg-secondary">
                            <ReleaseName>{row.releaseTitle}</ReleaseName>
                          </span>
                        )}
                        {/* What was grabbed, from where and how big: the facts a
                      person compares between rows, so one line under the
                      release instead of columns that pushed the actions off
                      the screen. A movie's one item is its title; saying it
                      again adds nothing. */}
                        <FactLine>
                          {row.itemSummary === '' ? null : <Fact>{row.itemSummary}</Fact>}
                          {row.quality === null ? null : <Fact>{qualityName(row.quality)}</Fact>}
                          {/* The client only: with the Client header gone, an indexer
                        name here would read as one. */}
                          {row.downloadClient === null ? null : <Fact>{row.downloadClient}</Fact>}
                          {row.releaseSize === null ? null : (
                            <Fact className="font-mono">{formatFileSize(row.releaseSize)}</Fact>
                          )}
                        </FactLine>
                      </div>
                    )
                  },
                  header: t('queue.column.title'),
                  id: 'title',
                  mobilePriority: 'primary',
                },
                {
                  cell: (row: QueueRow) =>
                    importWaits(row) ? (
                      <StatusPill tone="attention">{t('queue.importWaiting')}</StatusPill>
                    ) : (
                      <StatusPill tone={stateTone(row.state)}>
                        {row.state === 'grabbed' ? t('download.grabbed') : stateLabel(t, row.state)}
                      </StatusPill>
                    ),
                  header: t('queue.column.state'),
                  id: 'state',
                  mobilePriority: 'primary',
                },
                {
                  cell: (row: QueueRow) => <DownloadTransfer row={row} />,
                  header: t('download.column'),
                  id: 'transfer',
                  mobilePriority: 'primary',
                },
                {
                  cell: (row: QueueRow) => (
                    // Host messages can carry a magnet link or a path with no
                    // break opportunity; one of those widened the table past the
                    // screen and scrolled the actions out of view.
                    <div className="flex min-w-40 max-w-96 items-baseline gap-2">
                      <div className="grid min-w-0 flex-1 gap-1">
                        {/* One reason is read whole: the path it names is what to fix. */}
                        {importWaits(row) && row.importFailures.length === 1 ? (
                          <span className="[overflow-wrap:anywhere]">
                            {row.importFailures[0]?.reason}
                          </span>
                        ) : (
                          <LongText text={row.message} />
                        )}
                        {/* A full disk is nothing the client's settings fix. */}
                        {importWaits(row) &&
                        canConfigure &&
                        row.importFailures.some((failure) => failure.unseen) ? (
                          <Link
                            className="text-body-sm text-accent underline"
                            to="/settings/download-clients"
                          >
                            {t('queue.importWaiting.client')}
                          </Link>
                        ) : null}
                        {importWaits(row) ? null : <RejectionSummary row={row} />}
                      </div>
                      <div className="-my-1.5 empty:hidden">
                        <DownloadDetails row={row} />
                      </div>
                    </div>
                  ),
                  header: t('queue.column.detail'),
                  id: 'detail',
                },
                {
                  cell: (row: QueueRow) => <QueueActions onNotice={onNotice} row={row} />,
                  header: t('queue.column.actions'),
                  id: 'actions',
                  mobilePriority: 'primary',
                  role: 'actions',
                },
              ] satisfies readonly Column<QueueRow>[]
            ).filter((column) => canManage || (column.id !== 'select' && column.id !== 'actions'))}
            data-testid="queue-rows"
            // Six operational columns do not fit beside the
            // sidebar; below 80rem the rows are cards, so no action is ever past
            // the panel edge.
            ledgerBelow="wide"
            rowKey={(row) => row.id}
            rows={page.items}
          />
          <Pager
            onPage={onPage}
            page={page.page}
            pages={page.pages}
            size={size}
            total={page.total}
          />
        </>
      )}
    </>
  )
}

/** The selection with one id added or taken out, as a new set. */
function toggle(chosen: ReadonlySet<string>, id: string, select: boolean): ReadonlySet<string> {
  const next = new Set(chosen)
  if (select) next.add(id)
  else next.delete(id)
  return next
}
