import { createLazyFileRoute } from '@tanstack/react-router'

import { ProfilesPage } from '../features/profiles-page'

export const Route = createLazyFileRoute('/settings/profiles')({
  component: ProfilesPage,
})
