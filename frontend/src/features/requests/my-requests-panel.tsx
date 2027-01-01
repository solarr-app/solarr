import { useQuery } from '@tanstack/react-query'
import { useNavigate, useSearch } from '@tanstack/react-router'

import { requestablePosterUrl } from '../../api/artwork'
import { myRequestsQuery } from '../../api/queries'
import type { OwnRequest, RequestStatus } from '../../api/reads'
import { narrowDataQuery, useMediaQuery } from '../../design/use-media-query'
import { useI18n, useTranslate } from '../../i18n/i18n-context'
import { memberOf } from '../../routing/search'
import {
  requestStatusFilters,
  type RequestStatusFilter,
  type RequestsListSearch,
} from '../../routing/state'
import { Button, EmptyState, RadioGroup, Select, TextField } from '../../ui'
import { ReadState } from '../read-state'
import { PhoneFilterBar } from './phone-filter-bar'
import { RequestTitleLink } from './request-cells'
import { RequestList, type RequestListProps } from './request-list'
import { kindChoiceLabel, loadFailure, requestKindSwitchLabel } from './request-status'
import { SwipePager } from './swipe-pager'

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

/** URL-backed filters for `/requests` using `{ status, media, q }` (never `kind`). */
export function useRequestsListFilters(): {
  search: RequestsListSearch
  status: RequestStatusFilter
  media: string
  q: string
  update: (change: Partial<RequestsListSearch>, options?: { replace?: boolean }) => void
} {
  const raw: RequestsListSearch = useSearch({ strict: false })
  const navigate = useNavigate()
  const status: RequestStatusFilter = raw.status ?? 'all'
  const media = raw.media ?? 'all'
  const q = raw.q ?? ''
  const search: RequestsListSearch = {
    ...(raw.media === undefined ? {} : { media: raw.media }),
    ...(raw.q === undefined ? {} : { q: raw.q }),
    ...(raw.status === undefined || raw.status === 'all' ? {} : { status: raw.status }),
  }
  const update = (change: Partial<RequestsListSearch>, { replace = false } = {}) => {
    void navigate({
      replace,
      resetScroll: false,
      search: (current): RequestsListSearch => {
        const nextStatus =
          'status' in change ? change.status : memberOf(requestStatusFilters, current.status)
        const nextMedia = 'media' in change ? change.media : current.media
        const nextQ = 'q' in change ? change.q : current.q
        return {
          ...(nextMedia === undefined || nextMedia === 'all' ? {} : { media: nextMedia }),
          ...(nextQ === undefined || nextQ === '' ? {} : { q: nextQ }),
          ...(nextStatus === undefined || nextStatus === 'all' ? {} : { status: nextStatus }),
        }
      },
      to: '/requests',
    })
  }
  return { media, q, search, status, update }
}

/**
 * A list of requests under URL-backed controls: search (`q`), media type (`media`)
 * and status (`status`). On a phone the search sticks and the statuses are swiped between.
 */
export function FilteredRequests<TRow extends OwnRequest>({
  rows,
  searchPlaceholder,
  testId,
  ...list
}: Readonly<
  Omit<RequestListProps<TRow>, 'testId'> & { searchPlaceholder: string; testId: string }
>) {
  const { t } = useI18n()
  const isNarrow = useMediaQuery(narrowDataQuery)
  const { media: selectedKind, q: query, status, update } = useRequestsListFilters()

  const kinds = [...new Set(rows.map((row) => row.kind))].sort((a, b) => kindRank(a) - kindRank(b))
  const activeKind = selectedKind !== 'all' && kinds.includes(selectedKind) ? selectedKind : 'all'
  const term = query.trim().toLowerCase()
  const matches = (row: TRow) =>
    (activeKind === 'all' || row.kind === activeKind) &&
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
              update({ media: undefined, q: undefined, status: undefined })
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
      onChange={(next) => update({ q: next === '' ? undefined : next }, { replace: true })}
      placeholder={searchPlaceholder}
      type="search"
      value={query}
      variant="search"
    />
  )
  const kindOptions = [
    { id: 'all', label: kindChoiceLabel(t, 'all') },
    ...kinds.map((entry) => ({ id: entry, label: requestKindSwitchLabel(t, entry) })),
  ]
  const kindFilter =
    kinds.length > 1 ? (
      isNarrow ? (
        <RadioGroup
          label={t('requests.kind.label')}
          onChange={(next) => update({ media: next === 'all' ? undefined : next })}
          options={kindOptions.map((option) => ({ label: option.label, value: option.id }))}
          value={activeKind}
          variant="pills"
        />
      ) : (
        <Select
          className="w-full sm:w-auto sm:min-w-40"
          isActive={activeKind !== 'all'}
          label={t('requests.kind.label')}
          labelHidden
          onChange={(next) => update({ media: next === 'all' ? undefined : next })}
          options={kindOptions}
          value={activeKind}
        />
      )
    ) : undefined
  const phoneKindLabel = kindFilter === undefined ? undefined : kindChoiceLabel(t, activeKind)

  if (isNarrow) {
    return (
      // Not a grid, where the search would stick only within its own row.
      <div className="flex flex-col gap-2">
        <PhoneFilterBar active={0} kind={phoneKindLabel} search={search} testId="requests-bar">
          {kindFilter}
        </PhoneFilterBar>
        <SwipePager
          label={t('requests.list.filter.status')}
          onChange={(next) => update({ status: next === 'all' ? undefined : next })}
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
        onChange={(next) => update({ status: next === 'all' ? undefined : next })}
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
  const { search } = useRequestsListFilters()

  const isOver = (row: OwnRequest) => row.status === 'available' || row.status === 'removed'
  const ordered = [...rows.filter((row) => !isOver(row)), ...rows.filter(isOver)]
  return (
    <FilteredRequests
      caption={t('requests.list.caption')}
      posterUrl={(row) => requestablePosterUrl(row.kind, row.namespace, row.value)}
      renderLink={(row, className, title) => (
        <RequestTitleLink className={className} origin={{ search, to: '/requests' }} title={row}>
          {title}
        </RequestTitleLink>
      )}
      rows={ordered}
      searchPlaceholder={t('requests.list.filter.placeholder')}
      testId="my-requests-list"
    />
  )
}
