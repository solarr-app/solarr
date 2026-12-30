import { useTranslate } from '../../i18n/i18n-context'
import { EmptyState } from '../../ui'

/**
 * What a signed-in Requester sees at every address except Preferences while
 * requests are switched off.
 */
export function RequestsOffPage() {
  const t = useTranslate()
  return <EmptyState title={t('requests.off')} />
}
