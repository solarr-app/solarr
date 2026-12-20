import { createLazyFileRoute } from '@tanstack/react-router'

import { UsersPage } from '../features/users-page'

export const Route = createLazyFileRoute('/settings/users')({
  component: UsersPage,
})
