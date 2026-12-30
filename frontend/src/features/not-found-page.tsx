import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'

import { isRequester, sessionQuery } from '../api/queries'
import { useTranslate } from '../i18n/i18n-context'
import { librarySearchDefaults } from '../routing/state'
import { useStatePageTitle } from '../shell/page-title'
import { EmptyState } from '../ui'

/**
 * A wrong address, answered in the application rather than beside it.
 *
 * An unstyled "Not Found" with no way back reads as a broken host; this is the
 * same shell, the same heading, and one link out.
 */
export function NotFoundPage() {
  const t = useTranslate()
  useStatePageTitle(t('page.notFound.title'))
  const session = useQuery(sessionQuery()).data
  const requester = session !== undefined && isRequester(session)
  const linkClass = 'text-body-sm text-accent underline'
  return (
    <EmptyState
      action={
        requester ? (
          <Link className={linkClass} to="/requests">
            {t('notFound.home')}
          </Link>
        ) : (
          <Link className={linkClass} search={librarySearchDefaults} to="/library">
            {t('notFound.home')}
          </Link>
        )
      }
      description={t('notFound.description')}
      title={t('page.notFound.title')}
    />
  )
}
