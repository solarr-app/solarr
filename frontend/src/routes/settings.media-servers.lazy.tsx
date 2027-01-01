import { createLazyFileRoute } from '@tanstack/react-router'

import { ProvidersPage } from '../features/providers-page'

export const Route = createLazyFileRoute('/settings/media-servers')({
  component: MediaServersRoute,
})

function MediaServersRoute() {
  return <ProvidersPage kind="media-server" titleHidden />
}
