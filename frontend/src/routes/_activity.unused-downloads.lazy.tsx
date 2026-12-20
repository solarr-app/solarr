import { createLazyFileRoute } from '@tanstack/react-router'

import { UnusedDownloadsPage } from '../features/unused-downloads-page'

export const Route = createLazyFileRoute('/_activity/unused-downloads')({
  component: UnusedDownloadsPage,
})
