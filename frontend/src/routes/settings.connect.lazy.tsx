import { createLazyFileRoute } from '@tanstack/react-router'

import { ProvidersPage } from '../features/providers-page'

export const Route = createLazyFileRoute('/settings/connect')({
  component: ConnectRoute,
})

function ConnectRoute() {
  return <ProvidersPage kind="notifier" titleHidden />
}
