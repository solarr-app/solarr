import { createLazyFileRoute } from '@tanstack/react-router'

import { AllRequests } from '../features/requests/all-requests-page'
import { MyRequests } from '../features/requests/my-requests-panel'
import { RoleRefusal } from '../features/role-refusal'
import { useTranslate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import { Panel } from '../ui'

function RequestsIndexRoute() {
  const t = useTranslate()
  const canViewAll = usePermission('requests.view')
  const canManage = usePermission('library.manage')
  const canOwn = usePermission('requests.own')
  if (canViewAll) {
    return (
      <Panel title={t('requests.all.title')} titleHidden>
        <AllRequests />
      </Panel>
    )
  }
  if (canOwn || canManage) {
    return (
      <Panel title={t('requests.list.title')} titleHidden>
        <MyRequests />
      </Panel>
    )
  }
  return <RoleRefusal title={t('page.requests.title')} />
}

export const Route = createLazyFileRoute('/requests/')({
  component: RequestsIndexRoute,
})
