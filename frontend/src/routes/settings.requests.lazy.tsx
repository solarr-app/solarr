import { createLazyFileRoute } from '@tanstack/react-router'

import { RequestsSettingsPage } from '../features/requests-settings-page'

export const Route = createLazyFileRoute('/settings/requests')({
  component: RequestsSettingsRoute,
})

function RequestsSettingsRoute() {
  return <RequestsSettingsPage />
}
