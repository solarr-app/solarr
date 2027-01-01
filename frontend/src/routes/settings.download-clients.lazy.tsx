import { createLazyFileRoute } from '@tanstack/react-router'

import { CompletedDownloadsPanel } from '../features/completed-downloads-panel'
import { ProvidersPage } from '../features/providers-page'
import { StalledDownloadsPanel } from '../features/stalled-downloads-panel'

export const Route = createLazyFileRoute('/settings/download-clients')({
  component: DownloadClientsRoute,
})

function DownloadClientsRoute() {
  return (
    <div className="grid min-w-0 gap-6">
      <ProvidersPage kind="download-client" />
      <StalledDownloadsPanel />
      <CompletedDownloadsPanel />
    </div>
  )
}
