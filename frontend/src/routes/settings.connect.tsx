import { createFileRoute } from '@tanstack/react-router'

import { providerInstancesQuery } from '../api/queries'

// One Settings section per plugin kind, all rendering the providers page.
export const Route = createFileRoute('/settings/connect')({
  loader: ({ context }) => {
    void context.queryClient.prefetchQuery(providerInstancesQuery('notifier'))
  },
  staticData: { titleKey: 'providers.kind.notifier' },
})
