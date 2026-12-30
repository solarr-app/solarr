import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'

import { allRequestsQuery } from '../../api/queries'
import type { ListedRequest } from '../../api/reads'
import { useI18n, useTranslate } from '../../i18n/i18n-context'
import { usePermission } from '../../shell/permissions'
import { DataTable, EmptyState, Panel, type Column } from '../../ui'
import { ReadState } from '../read-state'
import { RoleRefusal } from '../role-refusal'
import { titleWithYear } from '../subject'
import { RequestStatusLabel } from './request-status'

/**
 * Everyone's requests, newest first, for an administrator (`requests.view`).
 * Read-only: each live title links to its library page, which does the rest.
 */
export function AllRequestsPage() {
  const t = useTranslate()
  const canView = usePermission('requests.view')
  const query = useQuery({ ...allRequestsQuery(), enabled: canView })
  if (!canView) return <RoleRefusal title={t('page.requests.title')} />

  return (
    <Panel title={t('requests.all.title')} titleHidden>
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
    </Panel>
  )
}

function AllRequestsList({ rows }: Readonly<{ rows: readonly ListedRequest[] }>) {
  const { formatDateTime, t } = useI18n()
  if (rows.length === 0) {
    return <EmptyState title={t('requests.all.empty')} />
  }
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
          <span className="grid min-w-0 gap-0.5">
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
            {row.partLabel === null ? null : (
              <span className="text-body-sm text-fg-secondary">{row.partLabel}</span>
            )}
          </span>
        )
      },
      header: t('requests.list.column.title'),
      id: 'title',
      mobilePriority: 'primary',
    },
    {
      cell: (row) => <RequestStatusLabel request={row} />,
      header: t('requests.list.column.status'),
      id: 'status',
      mobilePriority: 'primary',
    },
    {
      cell: (row) =>
        formatDateTime(new Date(row.requestedAt), { dateStyle: 'medium', relative: true }),
      header: t('requests.list.column.requested'),
      id: 'requested',
    },
  ]
  return (
    <DataTable
      caption={t('requests.all.caption')}
      columns={columns}
      data-testid="all-requests-list"
      rowKey={(row) => String(row.id)}
      rows={rows}
    />
  )
}
