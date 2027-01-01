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
import { titleWithYear } from '../subject'
import { FilteredRequests, useRequestsListFilters } from './my-requests-panel'
import { RequestTitleLink } from './request-cells'

/**
 * Everyone's requests, newest first, for an administrator (`requests.view`).
 * Each title opens its Discover detail page in the Frontend surface, with a
 * secondary Library link on held titles.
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
  const { search } = useRequestsListFilters()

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
      renderLink={(row, className, title) => (
        <RequestTitleLink className={className} origin={{ search, to: '/requests' }} title={row}>
          {title}
        </RequestTitleLink>
      )}
      renderSecondaryLink={(row) =>
        row.owner !== null && row.key !== null ? (
          <Link
            aria-label={`${t('nav.library')}: ${titleWithYear(row.title, row.year)}`}
            className="inline-flex min-h-6 items-center text-body-sm font-medium text-accent underline underline-offset-2 hover:text-accent-hover"
            params={{ key: row.key, owner: row.owner }}
            to="/library/$owner/$key"
          >
            {t('nav.library')}
          </Link>
        ) : null
      }
      rows={rows}
      searchPlaceholder={t('requests.all.filter.placeholder')}
      testId="all-requests-list"
    />
  )
}
