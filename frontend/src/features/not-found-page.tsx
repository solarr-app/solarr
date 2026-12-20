import { Link } from '@tanstack/react-router'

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
  return (
    <EmptyState
      action={
        <Link
          className="text-body-sm text-accent underline"
          search={librarySearchDefaults}
          to="/library"
        >
          {t('notFound.home')}
        </Link>
      }
      description={t('notFound.description')}
      title={t('page.notFound.title')}
    />
  )
}
