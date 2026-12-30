import { createLazyFileRoute } from '@tanstack/react-router'

import { MyRequestsPage } from '../features/requests/my-requests-page'
import { RoleRefusal } from '../features/role-refusal'
import { useTranslate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'

function RequestsIndexRoute() {
  const t = useTranslate()
  const canRequest = usePermission('requests.own') || usePermission('requests.view')
  return canRequest ? <MyRequestsPage /> : <RoleRefusal title={t('page.requests.title')} />
}

export const Route = createLazyFileRoute('/requests/')({
  component: RequestsIndexRoute,
})
