import { Link } from '@tanstack/react-router'

import { useTranslate } from '../i18n/i18n-context'
import { addSearchDefaults } from '../routing/state'
import { usePermission } from '../shell/permissions'
import { EmptyState } from '../ui'

/** A library with no titles at all, and the way to its first one. */
export function EmptyLibrary() {
  const t = useTranslate()
  const canAdd = usePermission('library.manage')
  return (
    <EmptyState
      action={
        canAdd ? (
          <Link className="text-body-sm text-accent underline" search={addSearchDefaults} to="/add">
            {t('library.emptyLibrary.add')}
          </Link>
        ) : undefined
      }
      description={t('library.emptyLibrary.description')}
      title={t('library.emptyLibrary.title')}
    />
  )
}
