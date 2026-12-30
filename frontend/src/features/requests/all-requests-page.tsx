import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useState } from 'react'

import { allRequestsQuery } from '../../api/queries'
import type { ListedRequest } from '../../api/reads'
import { kindLabel } from '../../i18n/host-words'
import { useI18n, useTranslate } from '../../i18n/i18n-context'
import { usePermission } from '../../shell/permissions'
import { Badge, Button, DataTable, EmptyState, Panel, type Column } from '../../ui'
import { ReadState } from '../read-state'
import { RoleRefusal } from '../role-refusal'
import { titleWithYear } from '../subject'
import {
  matchesStatusFilter,
  RequestsFilterBar,
  type RequestStatusFilter,
} from './my-requests-panel'
import { statusAndDateColumns, TitleCell } from './request-cells'

/**
 * Everyone's requests, newest first, for an administrator (`requests.view`).
 * Read-only: each live title links to its library page, which does the rest.
 */
export function AllRequestsPage() {
  const t = useTranslate()
  const canView = usePermission('requests.view')
  if (!canView) return <RoleRefusal title={t('page.requests.title')} />

  return (
    <Panel title={t('requests.all.title')} titleHidden>
      <AllRequests />
    </Panel>
  )
}

/** Everyone's requests table with status, media-type, and title/person filtering. */
export function AllRequests() {
  const t = useTranslate()
  const canView = usePermission('requests.view')
  const query = useQuery({ ...allRequestsQuery(), enabled: canView })
  return (
    <ReadState
      data={query.data}
      error={query.error}
      isPending={query.isPending}
      onRetry={() => void query.refetch()}
      pending="rows"
      subject={t('requests.all.pending')}
    >
      {(rows) => <AllRequestsList rows={rows} />}
    </ReadState>
  )
}

function AllRequestsList({ rows }: Readonly<{ rows: readonly ListedRequest[] }>) {
  const { formatDateTime, t } = useI18n()
  const [status, setStatus] = useState<RequestStatusFilter>('all')
  const [kind, setKind] = useState('all')
  const [query, setQuery] = useState('')

  if (rows.length === 0) {
    return <EmptyState title={t('requests.all.empty')} />
  }

  const kinds = [...new Set(rows.map((row) => row.kind))]
  const term = query.trim().toLowerCase()
  const filtered = rows.filter(
    (row) =>
      matchesStatusFilter(row.status, status) &&
      (kind === 'all' || row.kind === kind) &&
      (term === '' ||
        row.title.toLowerCase().includes(term) ||
        row.username.toLowerCase().includes(term) ||
        (row.partLabel?.toLowerCase().includes(term) ?? false)),
  )

  const columns: readonly Column<ListedRequest>[] = [
    {
      cell: (row) => <span className="min-w-0 break-words">{row.username}</span>,
      header: t('requests.all.column.person'),
      id: 'person',
      mobilePriority: 'primary',
    },
    {
      cell: (row) => {
        const heading = titleWithYear(row.title, row.year)
        return (
          <TitleCell part={row.partLabel}>
            {row.owner !== null && row.key !== null ? (
              <Link
                className="text-body font-medium text-fg underline decoration-transparent hover:text-accent hover:decoration-current"
                params={{ key: row.key, owner: row.owner }}
                to="/library/$owner/$key"
              >
                {heading}
              </Link>
            ) : (
              <span className="text-body font-medium text-fg">{heading}</span>
            )}
          </TitleCell>
        )
      },
      header: t('requests.list.column.title'),
      id: 'title',
      mobilePriority: 'primary',
    },
    {
      cell: (row) => <Badge>{kindLabel(t, row.kind)}</Badge>,
      header: t('requests.list.column.kind'),
      id: 'kind',
    },
    ...statusAndDateColumns<ListedRequest>(t, formatDateTime),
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
        searchPlaceholder={t('requests.all.filter.placeholder')}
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
          caption={t('requests.all.caption')}
          columns={columns}
          data-testid="all-requests-list"
          rowKey={(row) => String(row.id)}
          rows={filtered}
        />
      )}
    </div>
  )
}
