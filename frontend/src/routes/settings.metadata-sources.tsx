import { createFileRoute } from '@tanstack/react-router'

import { providerInstancesQuery } from '../api/queries'

// One Settings section per plugin kind, all rendering the providers page.
export const Route = createFileRoute('/settings/metadata-sources')({
  loader: ({ context }) => {
    void context.queryClient.prefetchQuery(providerInstancesQuery('metadata-provider'))
  },
  staticData: { titleKey: 'providers.kind.metadataProvider' },
})
