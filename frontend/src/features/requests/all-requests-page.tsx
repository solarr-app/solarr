import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'

import { requestablePosterUrl, targetPosterUrl } from '../../api/artwork'
import { allRequestsQuery } from '../../api/queries'
import type { ListedRequest } from '../../api/reads'
import { useTranslate } from '../../i18n/i18n-context'
import { usePermission } from '../../shell/permissions'
import { EmptyState, Panel } from '../../ui'
import { ReadState } from '../read-state'
import { RoleRefusal } from '../role-refusal'
import { FilteredRequests } from './my-requests-panel'
import { RequestTitleLink } from './request-cells'

/**
 * Everyone's requests, newest first, for an administrator (`requests.view`).
 * Read-only: each title opens its library page, which does the rest, or once
 * removed the page it can be asked for on.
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
  const t = useTranslate()

  if (rows.length === 0) {
    return <EmptyState title={t('requests.all.empty')} />
  }

  return (
    <FilteredRequests
      caption={t('requests.all.caption')}
      personOf={(row) => row.username}
      posterUrl={(row) =>
        row.owner !== null && row.key !== null
          ? targetPosterUrl(row.owner, row.key)
          : requestablePosterUrl(row.kind, row.namespace, row.value)
      }
      renderLink={(row, className, title) =>
        row.owner !== null && row.key !== null ? (
          <Link
            className={className}
            params={{ key: row.key, owner: row.owner }}
            to="/library/$owner/$key"
          >
            {title}
          </Link>
        ) : (
          // Removed from the library, it can still be looked at and asked for again.
          <RequestTitleLink className={className} title={row}>
            {title}
          </RequestTitleLink>
        )
      }
      rows={rows}
      searchPlaceholder={t('requests.all.filter.placeholder')}
      testId="all-requests-list"
    />
  )
}
