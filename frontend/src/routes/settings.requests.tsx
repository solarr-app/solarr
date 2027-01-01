import { createFileRoute } from '@tanstack/react-router'

export const Route = createFileRoute('/settings/requests')({
  staticData: { titleKey: 'page.settings.requests.title' },
})
