import { useTranslate } from '../i18n/i18n-context'
import { EmptyState, Panel } from '../ui'

/**
 * A page whose whole job is a write the signed-in role does not hold.
 *
 * Navigation does not offer such a page to that role, but an address can still
 * be typed or bookmarked; this says why nothing is offered rather than
 * presenting a form the host would refuse on submit.
 */
export function RoleRefusal({ title }: Readonly<{ title: string }>) {
  const t = useTranslate()
  return (
    <Panel title={title}>
      <EmptyState description={t('access.refused.description')} title={t('access.refused.title')} />
    </Panel>
  )
}
