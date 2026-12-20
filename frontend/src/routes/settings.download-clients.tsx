import { createFileRoute } from '@tanstack/react-router'

import { providerInstancesQuery } from '../api/queries'
import { stalledDownloadsQuery } from '../api/stalled-downloads'

// One Settings section per plugin kind, all rendering the providers page.
export const Route = createFileRoute('/settings/download-clients')({
  loader: ({ context }) => {
    void context.queryClient.prefetchQuery(providerInstancesQuery('download-client'))
    void context.queryClient.prefetchQuery(stalledDownloadsQuery())
  },
  staticData: { titleKey: 'providers.kind.downloadClient' },
})
