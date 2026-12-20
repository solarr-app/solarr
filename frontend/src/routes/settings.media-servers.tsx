import { createFileRoute } from '@tanstack/react-router'

import { providerInstancesQuery } from '../api/queries'

// One Settings section per plugin kind, all rendering the providers page.
export const Route = createFileRoute('/settings/media-servers')({
  loader: ({ context }) => {
    void context.queryClient.prefetchQuery(providerInstancesQuery('media-server'))
  },
  staticData: { titleKey: 'providers.kind.mediaServer' },
})
