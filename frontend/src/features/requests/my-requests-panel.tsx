import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { myRequestsQuery } from '../../api/queries'
import type { OwnRequest, RequestStatus } from '../../api/reads'
import { narrowDataQuery, useMediaQuery } from '../../design/use-media-query'
import { kindLabel } from '../../i18n/host-words'
import { useI18n, useTranslate } from '../../i18n/i18n-context'
import {
  Badge,
  BottomSheet,
  Button,
  type Column,
  DataTable,
  EmptyState,
  Icon,
  RadioGroup,
  TextField,
} from '../../ui'
import { ReadState } from '../read-state'
import { titleWithYear } from '../subject'
import { Dock } from './dock'
import { RequestTitleLink, statusAndDateColumns, TitleCell } from './request-cells'
import { loadFailure, requestKindSwitchLabel } from './request-status'
import { useDockRoom } from './use-dock-room'

export type RequestStatusFilter = 'all' | 'active' | 'waiting' | 'available'

const titleLinkClass =
  'text-body font-medium text-fg underline decoration-transparent hover:text-accent hover:decoration-current'

/** Whether a request's status falls into the selected filter bucket. */
export function matchesStatusFilter(status: RequestStatus, filter: RequestStatusFilter): boolean {
  if (filter === 'all') return true
  if (filter === 'active') {
    return status === 'searching' || status === 'downloading' || status === 'partly_available'
  }
  if (filter === 'waiting') {
    return status === 'not_found_yet' || status === 'not_out_yet' || status === 'on_hold'
  }
  return status === 'available'
}

/** Shared filter bar matching Discover's search + kind switch + pills layout. */
export function RequestsFilterBar({
  kind,
  kinds,
  onKindChange,
  onQueryChange,
  onStatusChange,
  query,
  searchPlaceholder,
  status,
}: Readonly<{
  kind: string
  kinds: readonly string[]
  onKindChange: (kind: string) => void
  onQueryChange: (query: string) => void
  onStatusChange: (status: RequestStatusFilter) => void
  query: string
  searchPlaceholder: string
  status: RequestStatusFilter
}>) {
  const t = useTranslate()
  const isNarrow = useMediaQuery(narrowDataQuery)
  const [isFiltersOpen, setIsFiltersOpen] = useState(false)
  useDockRoom(isNarrow, '5.5rem')

  const hasKindFilter = kinds.length > 1
  const activeFilters = kind !== 'all' && hasKindFilter ? 1 : 0
  const statusPills = (
    <div className="min-w-0 max-w-full overflow-x-auto [scrollbar-width:none]">
      <RadioGroup
        className="[&_[role=radiogroup]]:flex-nowrap [&_label]:whitespace-nowrap"
        label={t('requests.list.filter.status')}
        labelHidden
        onChange={onStatusChange}
        options={[
          { label: t('requests.kind.all'), value: 'all' },
          { label: t('requests.list.filter.active'), value: 'active' },
          { label: t('requests.list.filter.waiting'), value: 'waiting' },
          { label: t('requests.list.filter.available'), value: 'available' },
        ]}
        value={status}
        variant="pills"
      />
    </div>
  )

  if (isNarrow) {
    return (
      <>
        {statusPills}
        <Dock testId="requests-dock">
          <TextField
            className="min-w-0 flex-1"
            label={t('requests.list.filter.search')}
            labelHidden
            onChange={onQueryChange}
            placeholder={searchPlaceholder}
            type="search"
            value={query}
            variant="search"
          />
          {hasKindFilter ? (
            <Button className="shrink-0" onPress={() => setIsFiltersOpen(true)}>
              <Icon className="size-4 shrink-0" name="filter" />
              <span className="sr-only min-[24rem]:not-sr-only">{t('requests.filters.title')}</span>
              {activeFilters === 0 ? null : (
                <>
                  {' '}
                  <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-accent text-label tabular-nums text-fg-on-accent">
                    {activeFilters}
                  </span>{' '}
                  <span className="sr-only">{t('requests.filters.active')}</span>
                </>
              )}
            </Button>
          ) : null}
        </Dock>
        {hasKindFilter ? (
          <BottomSheet
            isOpen={isFiltersOpen}
            onOpenChange={setIsFiltersOpen}
            title={t('requests.filters.title')}
          >
            <div className="grid gap-4">
              <RadioGroup
                label={t('requests.kind.label')}
                onChange={onKindChange}
                options={[
                  { label: t('requests.kind.all'), value: 'all' },
                  ...kinds.map((entry) => ({
                    label: requestKindSwitchLabel(t, entry),
                    value: entry,
                  })),
                ]}
                value={kind}
                variant="pills"
              />
              <Button className="w-full" onPress={() => setIsFiltersOpen(false)} variant="primary">
                {t('requests.filters.done')}
              </Button>
            </div>
          </BottomSheet>
        ) : null}
      </>
    )
  }

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <TextField
          className="min-w-48 flex-1"
          label={t('requests.list.filter.search')}
          labelHidden
          onChange={onQueryChange}
          placeholder={searchPlaceholder}
          type="search"
          value={query}
          variant="search"
        />
        {hasKindFilter ? (
          <RadioGroup
            label={t('requests.kind.label')}
            labelHidden
            onChange={onKindChange}
            options={[
              { label: t('requests.kind.all'), value: 'all' },
              ...kinds.map((entry) => ({
                label: requestKindSwitchLabel(t, entry),
                value: entry,
              })),
            ]}
            value={kind}
            variant="segmented"
          />
        ) : null}
      </div>
      {statusPills}
    </div>
  )
}

/**
 * The reader's own requests in a full-width, filterable table.
 */
export function MyRequests() {
  const t = useTranslate()
  const mine = useQuery(myRequestsQuery())
  return (
    <ReadState
      data={mine.data}
      describe={(error) => loadFailure(t, error)}
      error={mine.error}
      isPending={mine.isPending}
      onRetry={() => void mine.refetch()}
      pending="rows"
      subject={t('requests.list.pending')}
    >
      {(rows) =>
        rows.length === 0 ? (
          <EmptyState title={t('requests.list.empty')} />
        ) : (
          <FilterableMyRequests rows={rows} />
        )
      }
    </ReadState>
  )
}

function FilterableMyRequests({ rows }: Readonly<{ rows: readonly OwnRequest[] }>) {
  const { formatDateTime, t } = useI18n()
  const [status, setStatus] = useState<RequestStatusFilter>('all')
  const [kind, setKind] = useState('all')
  const [query, setQuery] = useState('')

  const kinds = [...new Set(rows.map((row) => row.kind))]
  const term = query.trim().toLowerCase()
  const isOver = (row: OwnRequest) => row.status === 'available' || row.status === 'removed'
  const ordered = [...rows.filter((row) => !isOver(row)), ...rows.filter(isOver)]
  const filtered = ordered.filter(
    (row) =>
      matchesStatusFilter(row.status, status) &&
      (kind === 'all' || row.kind === kind) &&
      (term === '' ||
        row.title.toLowerCase().includes(term) ||
        (row.partLabel?.toLowerCase().includes(term) ?? false)),
  )

  const columns: readonly Column<OwnRequest>[] = [
    {
      cell: (row) => (
        <TitleCell part={row.partLabel}>
          <RequestTitleLink className={titleLinkClass} title={row}>
            {titleWithYear(row.title, row.year)}
          </RequestTitleLink>
        </TitleCell>
      ),
      header: t('requests.list.column.title'),
      id: 'title',
      mobilePriority: 'primary',
    },
    {
      cell: (row) => <Badge>{kindLabel(t, row.kind)}</Badge>,
      header: t('requests.list.column.kind'),
      id: 'kind',
    },
    ...statusAndDateColumns<OwnRequest>(t, formatDateTime),
  ]

  const hasFilters = status !== 'all' || kind !== 'all' || term !== ''
  return (
    <div className="grid gap-4">
      <RequestsFilterBar
        kind={kind}
        kinds={kinds}
        onKindChange={setKind}
        onQueryChange={setQuery}
        onStatusChange={setStatus}
        query={query}
        searchPlaceholder={t('requests.list.filter.placeholder')}
        status={status}
      />
      {filtered.length === 0 ? (
        <EmptyState
          action={
            hasFilters ? (
              <Button
                onPress={() => {
                  setStatus('all')
                  setKind('all')
                  setQuery('')
                }}
              >
                {t('requests.list.filter.clear')}
              </Button>
            ) : undefined
          }
          title={t('requests.list.filter.empty')}
        />
      ) : (
        <DataTable
          caption={t('requests.list.caption')}
          columns={columns}
          data-testid="my-requests-list"
          rowKey={(row) => String(row.id)}
          rows={filtered}
        />
      )}
    </div>
  )
}
