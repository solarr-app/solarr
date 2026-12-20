import { createFileRoute } from '@tanstack/react-router'

import { usersQuery } from '../api/accounts'
import { sessionKey, type Session } from '../api/queries'

export const Route = createFileRoute('/settings/users')({
  loader: ({ context }) => {
    // Only a role that may list accounts asks for them; anyone else is shown
    // the refusal without first earning a 403 from the host.
    const session = context.queryClient.getQueryData<Session>(sessionKey)
    if (session?.permissions.includes('users.manage') === true) {
      void context.queryClient.prefetchQuery(usersQuery())
    }
  },
  staticData: { titleKey: 'page.settings.users.title' },
})
