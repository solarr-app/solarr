import { createLazyFileRoute } from '@tanstack/react-router'

import { SystemStatusPage } from '../features/system-page'

export const Route = createLazyFileRoute('/system/status')({
  component: SystemStatusPage,
})
