import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { myRequestsQuery } from '../../api/queries'
import type { OwnRequest } from '../../api/reads'
import { kindLabel } from '../../i18n/host-words'
import { useI18n, useTranslate } from '../../i18n/i18n-context'
import { Badge, Button, type Column, DataTable, EmptyState } from '../../ui'
import { ReadState } from '../read-state'
import { titleWithYear } from '../subject'
import { RequestTitleLink, statusAndDateColumns, TitleCell } from './request-cells'
import { loadFailure, RequestStatusLabel } from './request-status'

const SHORT_LIST = 5

const titleLinkClass =
  'text-body font-medium text-fg underline decoration-transparent hover:text-accent hover:decoration-current'

/**
 * The reader's own requests: a few, what is under way first, or all of them with
 * their dates. `isWhole` is for where the list is the page.
 */
export function MyRequests({ isWhole = false }: Readonly<{ isWhole?: boolean }>) {
  const t = useTranslate()
  const mine = useQuery(myRequestsQuery())
  const [isFull, setIsFull] = useState(isWhole)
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
          <>
            {isFull ? <FullList rows={rows} /> : <ShortList rows={rows} />}
            {isWhole ? null : (
              <Button className="justify-self-start" onPress={() => setIsFull(!isFull)}>
                {t(isFull ? 'requests.mine.short' : 'requests.mine.full')}
              </Button>
            )}
          </>
        )
      }
    </ReadState>
  )
}

function ShortList({ rows }: Readonly<{ rows: readonly OwnRequest[] }>) {
  const isOver = (row: OwnRequest) => row.status === 'available' || row.status === 'removed'
  const first = [...rows.filter((row) => !isOver(row)), ...rows.filter(isOver)].slice(0, SHORT_LIST)
  return (
    <ul className="grid list-none p-0">
      {first.map((row) => (
        <li
          className="flex min-w-0 flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 border-t border-border py-row first:border-t-0 first:pt-0"
          key={row.id}
        >
          <span className="flex min-w-0 flex-wrap items-baseline gap-x-2">
            <RequestTitleLink className={titleLinkClass} title={row}>
              {titleWithYear(row.title, row.year)}
            </RequestTitleLink>
            {row.partLabel === null ? null : (
              <span className="text-body-sm text-fg-muted">{row.partLabel}</span>
            )}
          </span>
          <RequestStatusLabel request={row} />
        </li>
      ))}
    </ul>
  )
}

function FullList({ rows }: Readonly<{ rows: readonly OwnRequest[] }>) {
  const { formatDateTime, t } = useI18n()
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
    <DataTable
      caption={t('requests.list.caption')}
      columns={columns}
      data-testid="my-requests-list"
      rowKey={(row) => String(row.id)}
      rows={rows}
    />
  )
}
