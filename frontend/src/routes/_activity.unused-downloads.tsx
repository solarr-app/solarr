import { createFileRoute } from '@tanstack/react-router'

export const Route = createFileRoute('/_activity/unused-downloads')({
  staticData: { titleKey: 'page.unusedDownloads.title' },
})
