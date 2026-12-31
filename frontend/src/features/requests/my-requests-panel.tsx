import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { requestablePosterUrl } from '../../api/artwork'
import { myRequestsQuery } from '../../api/queries'
import type { OwnRequest, RequestStatus } from '../../api/reads'
import { narrowDataQuery, useMediaQuery } from '../../design/use-media-query'
import { useI18n, useTranslate } from '../../i18n/i18n-context'
import { Button, EmptyState, RadioGroup, TextField } from '../../ui'
import { ReadState } from '../read-state'
import { KindFilter } from './discovery-controls'
import { PhoneFilterBar } from './phone-filter-bar'
import { RequestTitleLink } from './request-cells'
import { RequestList, type RequestListProps } from './request-list'
import { kindChoiceLabel, loadFailure, requestKindSwitchLabel } from './request-status'
import { SwipePager } from './swipe-pager'

type RequestStatusFilter = 'all' | 'active' | 'waiting' | 'available'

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
  rows,
  searchPlaceholder,
  testId,
  ...list
}: Readonly<
  Omit<RequestListProps<TRow>, 'testId'> & { searchPlaceholder: string; testId: string }
>) {
  const { formatList, t } = useI18n()
  const isNarrow = useMediaQuery(narrowDataQuery)
  const [status, setStatus] = useState<RequestStatusFilter>('all')
  const [selectedKinds, setSelectedKinds] = useState<readonly string[]>([])
  const [query, setQuery] = useState('')

  const kinds = [...new Set(rows.map((row) => row.kind))].sort((a, b) => kindRank(a) - kindRank(b))
  const activeKinds = kinds.filter((entry) => selectedKinds.includes(entry))
  const isAllKinds = activeKinds.length === 0 || activeKinds.length === kinds.length
  const toggleKind = (kind: string, checked: boolean) => {
    if (isAllKinds) {
      const next = checked ? [kind] : kinds.filter((entry) => entry !== kind)
      setSelectedKinds(next.length === kinds.length ? [] : next)
      return
    }
    const next = checked ? [...activeKinds, kind] : activeKinds.filter((entry) => entry !== kind)
    setSelectedKinds(next.length === 0 || next.length === kinds.length ? [] : next)
  }
  const term = query.trim().toLowerCase()
  const matches = (row: TRow) =>
    (isAllKinds || activeKinds.includes(row.kind)) &&
    [row.title, row.partLabel, list.personOf?.(row)].some((words) =>
      words?.toLowerCase().includes(term),
    )
  const under = (shown: RequestStatusFilter) => {
    const found = rows.filter((row) => matchesStatusFilter(row.status, shown) && matches(row))
    return found.length === 0 ? (
      <EmptyState
        action={
          <Button
            onPress={() => {
              setStatus('all')
              setSelectedKinds([])
              setQuery('')
            }}
          >
            {t('requests.list.filter.clear')}
          </Button>
        }
        title={t('requests.list.filter.empty')}
      />
    ) : (
      <RequestList
        {...list}
        rows={found}
        // A phone also draws the lists a swipe reaches next.
        testId={shown === status ? testId : undefined}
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
      <KindFilter
        isAll={isAllKinds}
        kinds={kinds}
        onSelectAll={() => setSelectedKinds([])}
        onToggle={toggleKind}
        selected={activeKinds}
        variant={isNarrow ? 'list' : 'popover'}
      />
    ) : undefined
  const phoneKindLabel =
    kindFilter === undefined
      ? undefined
      : isAllKinds
        ? kindChoiceLabel(t, 'all')
        : formatList(activeKinds.map((entry) => requestKindSwitchLabel(t, entry)))

  if (isNarrow) {
    return (
      // Not a grid, where the search would stick only within its own row.
      <div className="flex flex-col gap-2">
        <PhoneFilterBar active={0} kind={phoneKindLabel} search={search} testId="requests-bar">
          {kindFilter}
        </PhoneFilterBar>
        <SwipePager
          label={t('requests.list.filter.status')}
          onChange={setStatus}
          options={statuses}
          renderPane={under}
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
      {under(status)}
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
  const t = useTranslate()

  const isOver = (row: OwnRequest) => row.status === 'available' || row.status === 'removed'
  const ordered = [...rows.filter((row) => !isOver(row)), ...rows.filter(isOver)]
  return (
    <FilteredRequests
      caption={t('requests.list.caption')}
      posterUrl={(row) => requestablePosterUrl(row.kind, row.namespace, row.value)}
      renderLink={(row, className, title) => (
        <RequestTitleLink className={className} title={row}>
          {title}
        </RequestTitleLink>
      )}
      rows={ordered}
      searchPlaceholder={t('requests.list.filter.placeholder')}
      testId="my-requests-list"
    />
  )
}
