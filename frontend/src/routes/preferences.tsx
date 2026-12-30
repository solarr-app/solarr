import { createFileRoute } from '@tanstack/react-router'

/**
 * The signed-in person's own choices, reached from the account menu by every
 * role. Not a Settings section: Settings is the administrator's, and a viewer
 * never sees its navigation entry.
 */
export const Route = createFileRoute('/preferences')({
  staticData: { requester: true, titleKey: 'page.preferences.title' },
})
