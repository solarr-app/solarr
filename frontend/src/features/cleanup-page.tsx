import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useEffect, useRef, useState } from 'react'

import { HostError } from '../api/host-error'
import { useSetCleanupExclusion, useStartCleanupScan } from '../api/mutations'
import {
  cleanupCandidatesQuery,
  cleanupScanQuery,
  cleanupScansQuery,
  pluginsQuery,
  providerInstancesQuery,
} from '../api/queries'
import type { CleanupCandidate, CleanupScan } from '../api/reads'
import { FilterBar, FilterCollapsible } from './filters'
import { useOfferedPlugins, useOffKinds } from './media-kinds'
import { ReadState } from './read-state'
import { useResponsivePaging } from './responsive-paging'
import { WriteState } from './write-state'
import { useI18n, useTranslate, type Translate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import {
  cleanupPresets,
  type CleanupDirection,
  type CleanupPreset,
  type CleanupSearch,
  type CleanupSort,
  type CleanupStatus,
} from '../routing/state'
import {
  Button,
  type Column,
  DataTable,
  EmptyState,
  ErrorState,
  Fact,
  FactLine,
  Pager,
  Panel,
  PendingState,
  RowActions,
  Select,
  type SelectOption,
  StatusLabel,
  StatusPill,
  type StatusTone,
  TextField,
  useHeldRowFocus,
  type PagerSize,
} from '../ui'

export type CleanupPageProps = {
  search: CleanupSearch
  onSearch: (next: Partial<CleanupSearch>) => void
}

const terminalStates = new Set(['completed', 'failed', 'interrupted'])

type ScanAttempt = {
  instanceKey: string
  knownReceiptIds: ReadonlySet<string>
  state: 'pending' | 'unknown'
}

function isUncertainScanStart(error: unknown): boolean {
  if (!(error instanceof HostError)) return true
  return error.status === 408 || error.status === 502 || error.status === 504
}

/** Whether audiobooks are switched on; not while the host has not said. */
function useAudiobooks(): boolean {
  const off = useOffKinds()
  return off.knownPresentationKinds.has('audiobook') && !off.presentationKinds.has('audiobook')
}

/** Whether a server's history is of books alone, which decides the words for it. */
function reviewsBooks(capabilities: readonly string[]): boolean {
  return (
    capabilities.includes('audiobook') &&
    !capabilities.includes('movie') &&
    !capabilities.includes('series')
  )
}

/** A review-only list from a complete media-server activity snapshot. */
export function CleanupPage({ onSearch, search }: CleanupPageProps) {
  const t = useTranslate()
  const providers = useQuery(providerInstancesQuery('media-server'))
  const receipts = useQuery(cleanupScansQuery())
  // A server of a kind that is off is not offered for a scan.
  const off = useOffKinds()
  const plugins = useQuery(pluginsQuery('media-server'))
  const offered = useOfferedPlugins(plugins.data)
  const withheld = new Set(
    plugins.data
      ?.filter((plugin) => offered !== undefined && !offered.includes(plugin))
      .map((plugin) => plugin.pluginId),
  )
  const available = (providers.data ?? []).filter(
    (provider) =>
      provider.enabled && provider.status === 'available' && !withheld.has(provider.pluginId),
  )
  const [instanceKey, setInstanceKey] = useState('')
  const [scanId, setScanId] = useState('')
  const [attempt, setAttempt] = useState<ScanAttempt | null>(null)

  const chosenInstance = available.some((provider) => provider.key === instanceKey)
    ? instanceKey
    : (available[0]?.key ?? '')
  const books = reviewsBooks(
    plugins.data?.find(
      (plugin) =>
        plugin.pluginId === available.find((provider) => provider.key === chosenInstance)?.pluginId,
    )?.capabilities ?? [],
  )
  const matchingReceipts = (receipts.data ?? []).filter(
    (receipt) => receipt.instanceKey === chosenInstance,
  )
  // Only the newest scan is reviewed; it supersedes every older snapshot.
  const chosenScanId = matchingReceipts.some((receipt) => receipt.id === scanId)
    ? scanId
    : attempt === null
      ? (matchingReceipts[0]?.id ?? '')
      : ''

  useEffect(() => {
    if (attempt?.state !== 'unknown' || receipts.data === undefined) return
    const recovered = receipts.data.find(
      (receipt) =>
        receipt.instanceKey === attempt.instanceKey &&
        (!attempt.knownReceiptIds.has(receipt.id) ||
          receipt.state === 'queued' ||
          receipt.state === 'running'),
    )
    if (recovered === undefined) return
    setScanId(recovered.id)
    setAttempt(null)
  }, [attempt, receipts.data])

  if (providers.isPending || receipts.isPending || plugins.isPending || off.isPending) {
    return (
      <Panel title={t('cleanup.title')} titleHidden>
        <PendingState subject={t('cleanup.pending')} />
      </Panel>
    )
  }
  if (providers.isError || receipts.isError) {
    return (
      <Panel title={t('cleanup.title')} titleHidden>
        <ErrorState
          description={(providers.error ?? receipts.error)?.message}
          onRetry={() => {
            void providers.refetch()
            void receipts.refetch()
          }}
        />
      </Panel>
    )
  }
  if (available.length === 0) return <CleanupSetup />

  return (
    <div className="grid gap-4">
      <Panel
        description={t(books ? 'cleanup.description.books' : 'cleanup.description')}
        title={t('cleanup.title')}
        titleHidden
      >
        <p className="max-w-prose text-body-sm text-fg-secondary">
          {t(books ? 'cleanup.boundary.books' : 'cleanup.boundary')}
        </p>
        <ScanControls
          books={books}
          instanceKey={chosenInstance}
          instances={available.map((provider) => ({ id: provider.key, label: provider.name }))}
          onInstance={(next) => {
            setInstanceKey(next)
            setScanId('')
            setAttempt(null)
            onSearch({ page: 1 })
          }}
          onStart={() => {
            setAttempt({
              instanceKey: chosenInstance,
              knownReceiptIds: new Set(matchingReceipts.map((receipt) => receipt.id)),
              state: 'pending',
            })
          }}
          onFailed={() => {
            setAttempt(null)
          }}
          onDismiss={() => {
            setAttempt(null)
          }}
          onSuccess={(id) => {
            setScanId(id)
            setAttempt(null)
            onSearch({ page: 1 })
          }}
          onUncertain={() => {
            setAttempt((current) => (current === null ? null : { ...current, state: 'unknown' }))
            void receipts.refetch()
          }}
        />
      </Panel>
      <Review
        attempt={attempt}
        books={books}
        onCheck={() => void receipts.refetch()}
        onDismiss={() => setAttempt(null)}
        onSearch={onSearch}
        scanId={chosenScanId}
        search={search}
      />
    </div>
  )
}

function CleanupSetup() {
  const t = useTranslate()
  const canConfigure = usePermission('settings.manage')
  // With audiobooks on, more than one kind of server answers for a review.
  const audiobooks = useAudiobooks()
  return (
    <Panel title={t('cleanup.title')} titleHidden>
      <EmptyState
        action={
          canConfigure ? (
            <Link
              className="inline-flex min-h-control items-center rounded-sm bg-accent px-3 py-1.5 text-body font-medium text-fg-on-accent"
              to="/settings/media-servers"
            >
              {t(audiobooks ? 'cleanup.setup.action.any' : 'cleanup.setup.action')}
            </Link>
          ) : undefined
        }
        description={t(audiobooks ? 'cleanup.setup.description.any' : 'cleanup.setup.description')}
        title={t('cleanup.setup.title')}
      />
    </Panel>
  )
}

function ScanControls({
  books,
  instanceKey,
  instances,
  onDismiss,
  onFailed,
  onInstance,
  onStart,
  onSuccess,
  onUncertain,
}: Readonly<{
  books: boolean
  instanceKey: string
  instances: readonly SelectOption<string>[]
  onDismiss: () => void
  onFailed: () => void
  onInstance: (key: string) => void
  onStart: () => void
  onSuccess: (id: string) => void
  onUncertain: () => void
}>) {
  const t = useTranslate()
  // Choosing a connection reads its reviews; scanning is a library write.
  const canScan = usePermission('library.manage')
  const [age, setAge] = useState('60')
  const start = useStartCleanupScan()
  const ageDays = Number(age)
  const valid = Number.isInteger(ageDays) && ageDays >= 1 && ageDays <= 36_500
  return (
    <div className="grid min-w-0 gap-3">
      <div className="grid min-w-0 gap-3 sm:grid-cols-[minmax(0,1fr)_10rem_auto] sm:items-end">
        <Select
          label={t(books ? 'cleanup.connector.books' : 'cleanup.connector')}
          onChange={onInstance}
          options={instances}
          value={instanceKey}
        />
        {canScan ? (
          <>
            <TextField
              errorMessage={valid ? undefined : t('cleanup.age.invalid')}
              isInvalid={!valid}
              label={t('cleanup.age')}
              onChange={setAge}
              type="number"
              value={age}
            />
            <Button
              isDisabled={!valid}
              isPending={start.isPending}
              onPress={() => {
                onStart()
                start.mutate(
                  { ageDays, instanceKey },
                  {
                    onError: (error) => (isUncertainScanStart(error) ? onUncertain() : onFailed()),
                    onSuccess: (scan) => onSuccess(scan.id),
                  },
                )
              }}
              variant="primary"
            >
              {start.isPending ? t('cleanup.scanning') : t('cleanup.scan')}
            </Button>
          </>
        ) : null}
      </div>
      {canScan ? (
        <WriteState
          error={start.error}
          failedTitle={t('cleanup.scan.failed')}
          isPending={start.isPending}
          onDismiss={() => {
            start.reset()
            onDismiss()
          }}
          subject={t('cleanup.scan.subject')}
        />
      ) : null}
    </div>
  )
}

function Review({
  attempt,
  books,
  onCheck,
  onDismiss,
  onSearch,
  scanId,
  search,
}: Readonly<{
  attempt: ScanAttempt | null
  books: boolean
  onCheck: () => void
  onDismiss: () => void
  onSearch: (next: Partial<CleanupSearch>) => void
  scanId: string
  search: CleanupSearch
}>) {
  const t = useTranslate()
  if (attempt !== null) {
    return (
      <Panel title={t('cleanup.results.title')}>
        {attempt.state === 'pending' ? (
          <PendingState subject={t('cleanup.scan.receipt')} />
        ) : (
          <ErrorState
            action={
              <Button onPress={onDismiss} variant="ghost">
                {t('action.dismiss')}
              </Button>
            }
            description={t('cleanup.scan.unknown.description')}
            onRetry={onCheck}
            retryLabel={t('cleanup.scan.unknown.check')}
            title={t('cleanup.scan.unknown.title')}
          />
        )}
      </Panel>
    )
  }
  if (scanId.length === 0) {
    return (
      <Panel title={t('cleanup.results.title')}>
        <EmptyState description={t('cleanup.empty.description')} title={t('cleanup.empty')} />
      </Panel>
    )
  }
  return (
    <Panel title={t('cleanup.results.title')}>
      <ScanResult books={books} key={scanId} onSearch={onSearch} scanId={scanId} search={search} />
    </Panel>
  )
}

/** Every row of a snapshot past its window reads stale, so it has nothing to review. */
function isExpired(scan: CleanupScan): boolean {
  return (
    scan.state === 'completed' &&
    scan.expiresAt !== null &&
    Date.now() >= new Date(scan.expiresAt).getTime()
  )
}

function ScanResult({
  books,
  onSearch,
  scanId,
  search,
}: Readonly<{
  books: boolean
  scanId: string
  search: CleanupSearch
  onSearch: CleanupPageProps['onSearch']
}>) {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  const queryClient = useQueryClient()
  const scan = useQuery(cleanupScanQuery(scanId))
  useEffect(() => {
    if (scan.data === undefined) return
    queryClient.setQueryData<readonly CleanupScan[]>(['cleanup-scans'], (current = []) => {
      const existing = current.find((candidate) => candidate.id === scan.data?.id)
      if (existing === scan.data) return current
      return [
        scan.data as CleanupScan,
        ...current.filter((candidate) => candidate.id !== scan.data?.id),
      ].slice(0, 20)
    })
  }, [queryClient, scan.data])
  if (scan.isPending) return <PendingState subject={t('cleanup.scan.receipt')} />
  if (scan.isError) {
    return <ErrorState description={scan.error.message} onRetry={() => void scan.refetch()} />
  }
  if (!terminalStates.has(scan.data.state)) return <ScanSummary books={books} scan={scan.data} />
  if (scan.data.state === 'failed' || scan.data.state === 'interrupted') {
    return <ScanSummary books={books} scan={scan.data} />
  }
  if (isExpired(scan.data)) {
    return (
      <EmptyState
        description={t('cleanup.expired.description', {
          date: formatDateTime(new Date(scan.data.expiresAt as string), {
            dateStyle: 'medium',
            timeStyle: 'short',
          }),
        })}
        title={t('cleanup.expired')}
      />
    )
  }
  return (
    <>
      <ScanSummary books={books} scan={scan.data} />
      <CandidateReview books={books} onSearch={onSearch} scan={scan.data} search={search} />
    </>
  )
}

function ScanSummary({ books, scan }: Readonly<{ books: boolean; scan: CleanupScan }>) {
  const t = useTranslate()
  const { formatDateTime, formatNumber } = useI18n()
  return (
    <div className="grid gap-2 rounded-md border border-border bg-surface-sunken p-3">
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <StatusPill tone={scanTone(scan.state)}>{scanStateLabel(t, scan.state)}</StatusPill>
        <span className="text-body-sm text-fg-secondary">
          {t('cleanup.scan.created', {
            date: formatDateTime(new Date(scan.created), {
              dateStyle: 'medium',
              timeStyle: 'short',
            }),
          })}
        </span>
      </div>
      <p className="text-body-sm text-fg-secondary">
        {scan.state === 'completed'
          ? t(books ? 'cleanup.scan.complete.books' : 'cleanup.scan.complete', {
              accounts: formatNumber(scan.userCount),
              rows: formatNumber(scan.rowCount),
            })
          : scan.message}
      </p>
      <p className="text-body-sm text-fg-muted">
        {t('cleanup.scan.threshold', { days: formatNumber(scan.ageDays) })}
      </p>
      {scan.expiresAt === null ? null : (
        <p className="text-body-sm text-fg-muted">
          {t('cleanup.scan.freshUntil', {
            date: formatDateTime(new Date(scan.expiresAt), {
              dateStyle: 'medium',
              timeStyle: 'short',
            }),
          })}
        </p>
      )}
    </div>
  )
}

function CandidateReview({
  books,
  onSearch,
  scan,
  search,
}: Readonly<{
  books: boolean
  scan: CleanupScan
  search: CleanupSearch
  onSearch: CleanupPageProps['onSearch']
}>) {
  const t = useTranslate()
  const audiobooks = useAudiobooks()
  // A linked or remembered choice of an off kind asks about everything; what is
  // stored stays, for when the kind is on again.
  const preset = search.preset === 'audiobooks' && !audiobooks ? 'all' : search.preset
  const paging = useResponsivePaging(search.page, (page) => onSearch({ page }), 'cleanup')
  const candidates = useQuery(
    cleanupCandidatesQuery({
      direction: search.direction,
      limit: paging.pageSize,
      offset: (paging.page - 1) * paging.pageSize,
      preset,
      scanId: scan.id,
      sort: search.sort,
      status: search.status,
    }),
  )
  // Excluding a candidate takes its row out of the default view, and the
  // focused Exclude with it.
  const region = useRef<HTMLDivElement>(null)
  const held = useHeldRowFocus(region)
  return (
    <div className="contents" ref={region} {...held}>
      <p className="max-w-prose text-body-sm text-fg-muted">{t('cleanup.sizeCaveat')}</p>
      <FilterBar
        collapsible={{
          activeCount:
            Number(preset !== 'all') +
            Number(search.status !== 'candidate') +
            Number(search.sort !== 'title') +
            Number(search.direction !== 'asc'),
        }}
      >
        <FilterCollapsible>
          <CleanupFilter
            label={t('cleanup.filter.preset')}
            onChange={(next) => onSearch({ page: 1, preset: next })}
            options={presetOptions(t, audiobooks)}
            value={preset}
          />
          <CleanupFilter
            label={t('cleanup.filter.status')}
            onChange={(status) => onSearch({ page: 1, status })}
            options={statusOptions(t, books)}
            value={search.status}
          />
          <CleanupFilter
            label={t('cleanup.filter.sort')}
            onChange={(sort) => onSearch({ page: 1, sort })}
            options={sortOptions(t)}
            value={search.sort}
          />
          <CleanupFilter
            label={t('cleanup.filter.direction')}
            onChange={(direction) => onSearch({ direction, page: 1 })}
            options={directionOptions(t)}
            value={search.direction}
          />
        </FilterCollapsible>
      </FilterBar>
      <ReadState
        data={candidates.data}
        error={candidates.error}
        isPending={candidates.isPending}
        onRetry={() => void candidates.refetch()}
        pending="rows"
        subject={t('cleanup.candidates.pending')}
      >
        {(page) => (
          <CandidateRows
            onExcluded={() => onSearch({ page: 1 })}
            onPage={(next) => onSearch({ page: next })}
            size={paging.size}
            page={page}
          />
        )}
      </ReadState>
    </div>
  )
}

function CleanupFilter<T extends string>({
  label,
  onChange,
  options,
  value,
}: Readonly<{
  label: string
  onChange: (value: T) => void
  options: readonly SelectOption<T>[]
  value: T
}>) {
  return (
    <Select
      className="w-full sm:w-auto sm:min-w-40"
      isActive={value !== options[0]?.id}
      label={label}
      onChange={onChange}
      options={options}
      value={value}
    />
  )
}

function CandidateRows({
  onExcluded,
  onPage,
  page,
  size,
}: Readonly<{
  onExcluded: () => void
  onPage: (page: number) => void
  /** The rows-per-page choice. */
  size: PagerSize | undefined
  page: import('../api/reads').CleanupCandidates
}>) {
  const t = useTranslate()
  // Excluding a title is a library write (ADR-0054).
  const canExclude = usePermission('library.manage')
  const current = Math.floor(page.offset / page.limit) + 1
  const pages = Math.max(1, Math.ceil(page.total / page.limit))
  if (page.items.length === 0) {
    return (
      <>
        <EmptyState
          description={t('cleanup.candidates.empty.description')}
          title={t('cleanup.candidates.empty')}
        />
        {page.total > 0 ? (
          <Pager onPage={onPage} page={current} pages={pages} size={size} total={page.total} />
        ) : null}
      </>
    )
  }
  return (
    <>
      <p aria-live="polite" className="tabular-nums text-body-sm text-fg-muted">
        {t('cleanup.total', { count: page.total })}
      </p>
      <DataTable
        caption={t('cleanup.results.caption')}
        columns={candidateColumns(t, onExcluded).filter(
          (column) => canExclude || column.id !== 'actions',
        )}
        data-testid="cleanup-candidates"
        rowKey={(row) => `${row.target.owner}/${row.target.key}`}
        rows={page.items}
      />
      <Pager onPage={onPage} page={current} pages={pages} size={size} total={page.total} />
    </>
  )
}

function candidateColumns(
  t: Translate,
  onExcluded: () => void,
): readonly Column<CleanupCandidate>[] {
  return [
    {
      cell: (row) => (
        <span className="grid min-w-0 gap-0.5">
          <Link
            className="min-w-0 break-words text-fg underline decoration-transparent hover:decoration-current"
            params={row.target}
            search={{
              cutoffUnmet: false,
              descending: false,
              kind: undefined,
              missingOnly: false,
              monitored: undefined,
              page: 1,
              query: undefined,
              sort: 'title',
              tagIds: [],
            }}
            to="/library/$owner/$key"
          >
            {row.title}
          </Link>
          <span className="text-body-sm text-fg-muted">{presetLabel(t, row.preset)}</span>
        </span>
      ),
      header: t('cleanup.column.title'),
      id: 'title',
      mobilePriority: 'primary',
    },
    {
      cell: (row) => (
        <span className="grid gap-1">
          <StatusLabel tone={candidateTone(row.status)}>
            {statusLabel(t, row.status, row.preset === 'audiobooks')}
          </StatusLabel>
          <span className="text-body-sm text-fg-secondary">{row.reason}</span>
          <span className="text-body-sm text-fg-muted">{row.matchReason}</span>
        </span>
      ),
      header: t('cleanup.column.review'),
      id: 'review',
      mobilePriority: 'primary',
    },
    {
      cell: (row) => <CandidateFacts row={row} />,
      header: t('cleanup.column.facts'),
      id: 'facts',
    },
    {
      cell: (row) => (
        <RowActions>
          <Exclusion onExcluded={onExcluded} row={row} />
        </RowActions>
      ),
      header: t('cleanup.column.actions'),
      id: 'actions',
      mobilePriority: 'primary',
      role: 'actions',
    },
  ]
}

function CandidateFacts({ row }: Readonly<{ row: CleanupCandidate }>) {
  const t = useTranslate()
  const { formatDateTime, formatFileSize } = useI18n()
  // One fact line, as every list row: four labelled lines made each candidate
  // the tallest row on the page. The age is the added date's own measure, so
  // it rides beside it; an unknown date is simply not stated.
  const book = row.preset === 'audiobooks'
  return (
    <FactLine className="min-w-48 max-w-96">
      {row.addedAt === null ? null : (
        <Fact>
          {row.ageDays === null
            ? t(book ? 'cleanup.fact.added.books' : 'cleanup.fact.added', {
                date: formatDateTime(new Date(row.addedAt), { dateStyle: 'medium' }),
              })
            : t(book ? 'cleanup.fact.addedAge.books' : 'cleanup.fact.addedAge', {
                age: t('cleanup.days', { count: row.ageDays }),
                date: formatDateTime(new Date(row.addedAt), { dateStyle: 'medium' }),
              })}
        </Fact>
      )}
      <Fact className="font-mono">{formatFileSize(row.sizeBytes)}</Fact>
      <Fact>{t('cleanup.fact.files', { count: row.fileCount })}</Fact>
    </FactLine>
  )
}

function Exclusion({
  onExcluded,
  row,
}: Readonly<{ onExcluded: () => void; row: CleanupCandidate }>) {
  const t = useTranslate()
  const mutation = useSetCleanupExclusion()
  return (
    <div className="grid gap-2">
      <Button
        aria-label={t(row.excluded ? 'cleanup.include.label' : 'cleanup.exclude.label', {
          title: row.title,
        })}
        isPending={mutation.isPending}
        onPress={() =>
          mutation.mutate(
            { excluded: !row.excluded, target: row.target },
            { onSuccess: onExcluded },
          )
        }
        variant="secondary"
      >
        {row.excluded ? t('cleanup.include') : t('cleanup.exclude')}
      </Button>
      <WriteState
        error={mutation.error}
        about={row.title}
        failedTitle={t('cleanup.exclusion.failed')}
        floating
        isPending={mutation.isPending}
        onDismiss={() => mutation.reset()}
        subject={t('cleanup.exclusion.subject')}
      />
    </div>
  )
}

function scanTone(state: CleanupScan['state']): StatusTone {
  if (state === 'completed') return 'ok'
  if (state === 'failed' || state === 'interrupted') return 'critical'
  return 'active'
}

function candidateTone(status: string): StatusTone {
  if (status === 'candidate') return 'attention'
  if (status === 'watched' || status === 'protected' || status === 'young') return 'ok'
  if (status === 'excluded') return 'idle'
  return 'critical'
}

function scanStateLabel(t: Translate, state: CleanupScan['state']): string {
  return t(`cleanup.scan.state.${state}` as Parameters<Translate>[0])
}

function statusLabel(t: Translate, status: string, book: boolean): string {
  if (book && status === 'watched') return t('cleanup.status.watched.books')
  const known = [
    'candidate',
    'excluded',
    'protected',
    'watched',
    'young',
    'unknown',
    'unmatched',
    'ambiguous',
    'stale',
    'unavailable',
  ]
  return known.includes(status) ? t(`cleanup.status.${status}` as Parameters<Translate>[0]) : status
}

function presetLabel(t: Translate, preset: CleanupCandidate['preset']): string {
  return t(`cleanup.preset.${preset}` as Parameters<Translate>[0])
}

function presetOptions(t: Translate, audiobooks: boolean): readonly SelectOption<CleanupPreset>[] {
  return cleanupPresets
    .filter((id) => audiobooks || id !== 'audiobooks')
    .map((id) => ({
      id,
      label:
        id === 'all' && audiobooks
          ? t('cleanup.preset.all.books')
          : t(`cleanup.preset.${id}` as Parameters<Translate>[0]),
    }))
}

function statusOptions(t: Translate, books: boolean): readonly SelectOption<CleanupStatus>[] {
  return [
    'candidate',
    'all',
    'excluded',
    'protected',
    'watched',
    'young',
    'unknown',
    'unmatched',
    'ambiguous',
    'stale',
    'unavailable',
  ].map((id) => ({
    id: id as CleanupStatus,
    label: id === 'all' ? t('cleanup.status.all') : statusLabel(t, id, books),
  }))
}

function sortOptions(t: Translate): readonly SelectOption<CleanupSort>[] {
  return ['title', 'age', 'size'].map((id) => ({
    id: id as CleanupSort,
    label: t(`cleanup.sort.${id}` as Parameters<Translate>[0]),
  }))
}

function directionOptions(t: Translate): readonly SelectOption<CleanupDirection>[] {
  return [
    { id: 'asc', label: t('cleanup.direction.asc') },
    { id: 'desc', label: t('cleanup.direction.desc') },
  ]
}
