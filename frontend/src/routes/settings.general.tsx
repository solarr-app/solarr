import { createFileRoute } from '@tanstack/react-router'

export const Route = createFileRoute('/settings/general')({
  staticData: { titleKey: 'page.settings.general.title' },
})
