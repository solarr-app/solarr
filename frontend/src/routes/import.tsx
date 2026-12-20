import { createFileRoute } from '@tanstack/react-router'

export const Route = createFileRoute('/import')({
  staticData: { titleKey: 'page.import.title' },
})
