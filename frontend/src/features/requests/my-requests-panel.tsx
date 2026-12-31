import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { myRequestsQuery } from '../../api/queries'
import type { OwnRequest, RequestStatus } from '../../api/reads'
import { narrowDataQuery, useMediaQuery } from '../../design/use-media-query'
import { kindLabel } from '../../i18n/host-words'
import { useI18n, useTranslate } from '../../i18n/i18n-context'
import { Badge, Button, type Column, DataTable, EmptyState, RadioGroup, TextField } from '../../ui'
import { ReadState } from '../read-state'
import { titleWithYear } from '../subject'
import { PhoneFilterBar } from './phone-filter-bar'
import { RequestTitleLink, statusAndDateColumns, TitleCell } from './request-cells'
import { kindChoiceLabel, loadFailure, requestKindSwitchLabel } from './request-status'
import { SwipePager } from './swipe-pager'

type RequestStatusFilter = 'all' | 'active' | 'waiting' | 'available'

const titleLinkClass =
  'text-body font-medium text-fg underline decoration-transparent hover:text-accent hover:decoration-current'

/** The order Discover lists the media types in; one this client does not know goes last. */
const kindOrder: readonly string[] = ['movie', 'series', 'audiobook']

function kindRank(kind: string): number {
  const index = kindOrder.indexOf(kind)
  return index === -1 ? kindOrder.length : index
}

/** Whether a request's status falls into the selected filter bucket. */
function matchesStatusFilter(status: RequestStatus, filter: RequestStatusFilter): boolean {
  if (filter === 'all') return true
  if (filter === 'active') {
    return status === 'searching' || status === 'downloading' || status === 'partly_available'
  }
  if (filter === 'waiting') {
    return status === 'not_found_yet' || status === 'not_out_yet' || status === 'on_hold'
  }
  return status === 'available'
}

/**
 * A list of requests under the same controls as Discover: search, media type and
 * status. On a phone the search sticks and the statuses are swiped between.
 */
export function FilteredRequests<TRow extends OwnRequest>({
  alsoSearched,
  caption,
  columns,
  rows,
  searchPlaceholder,
  testId,
}: Readonly<{
  /** What the search reads of a row besides its title and part. */
  alsoSearched?: (row: TRow) => string
  caption: string
  columns: readonly Column<TRow>[]
  rows: readonly TRow[]
  searchPlaceholder: string
  testId: string
}>) {
  const t = useTranslate()
  const isNarrow = useMediaQuery(narrowDataQuery)
  const [status, setStatus] = useState<RequestStatusFilter>('all')
  const [kind, setKind] = useState('all')
  const [query, setQuery] = useState('')

  const kinds = [...new Set(rows.map((row) => row.kind))].sort((a, b) => kindRank(a) - kindRank(b))
  const term = query.trim().toLowerCase()
  const matches = (row: TRow) =>
    (kind === 'all' || row.kind === kind) &&
    [row.title, row.partLabel, alsoSearched?.(row)].some((words) =>
      words?.toLowerCase().includes(term),
    )
  const list = (shown: RequestStatusFilter) => {
    const found = rows.filter((row) => matchesStatusFilter(row.status, shown) && matches(row))
    return found.length === 0 ? (
      <EmptyState
        action={
          <Button
            onPress={() => {
              setStatus('all')
              setKind('all')
              setQuery('')
            }}
          >
            {t('requests.list.filter.clear')}
          </Button>
        }
        title={t('requests.list.filter.empty')}
      />
    ) : (
      <DataTable
        caption={caption}
        columns={columns}
        // A phone also draws the lists a swipe reaches next.
        {...(shown === status ? { 'data-testid': testId } : {})}
        rowKey={(row) => String(row.id)}
        rows={found}
      />
    )
  }

  const statuses = [
    { label: t('requests.kind.all'), value: 'all' },
    { label: t('requests.list.filter.active'), value: 'active' },
    { label: t('requests.list.filter.waiting'), value: 'waiting' },
    { label: t('requests.list.filter.available'), value: 'available' },
  ] as const satisfies readonly { label: string; value: RequestStatusFilter }[]
  const search = (
    <TextField
      className={isNarrow ? 'min-w-0 flex-1' : 'min-w-48 flex-1'}
      label={t('requests.list.filter.search')}
      labelHidden
      onChange={setQuery}
      placeholder={searchPlaceholder}
      type="search"
      value={query}
      variant="search"
    />
  )
  const kindFilter =
    kinds.length > 1 ? (
      <RadioGroup
        label={t('requests.kind.label')}
        labelHidden={!isNarrow}
        onChange={setKind}
        options={[
          { label: kindChoiceLabel(t, 'all'), value: 'all' },
          ...kinds.map((entry) => ({ label: requestKindSwitchLabel(t, entry), value: entry })),
        ]}
        value={kind}
        variant={isNarrow ? 'pills' : 'segmented'}
      />
    ) : undefined

  if (isNarrow) {
    return (
      // Not a grid, where the search would stick only within its own row.
      <div className="flex flex-col gap-2">
        <PhoneFilterBar
          active={0}
          kind={kindFilter === undefined ? undefined : kindChoiceLabel(t, kind)}
          search={search}
          testId="requests-bar"
        >
          {kindFilter}
        </PhoneFilterBar>
        <SwipePager
          label={t('requests.list.filter.status')}
          onChange={setStatus}
          options={statuses}
          renderPane={list}
          value={status}
        />
      </div>
    )
  }

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-3">
      <div className="flex flex-wrap items-center gap-3">
        {kindFilter}
        {search}
      </div>
      <RadioGroup
        label={t('requests.list.filter.status')}
        labelHidden
        onChange={setStatus}
        options={statuses}
        value={status}
        variant="pills"
      />
      {list(status)}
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

  const isOver = (row: OwnRequest) => row.status === 'available' || row.status === 'removed'
  const ordered = [...rows.filter((row) => !isOver(row)), ...rows.filter(isOver)]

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

  return (
    <FilteredRequests
      caption={t('requests.list.caption')}
      columns={columns}
      rows={ordered}
      searchPlaceholder={t('requests.list.filter.placeholder')}
      testId="my-requests-list"
    />
  )
}
