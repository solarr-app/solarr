import { createFileRoute } from '@tanstack/react-router'

import { ActivitySection } from '../features/activity-nav'

/**
 * Downloads, History and Blocklist as one Activity section, as Sonarr
 * and Radarr group Queue, History and Blocklist. Pathless: the pages keep
 * their own addresses, and this layout only holds what they share.
 */
export const Route = createFileRoute('/_activity')({
  component: ActivitySection,
})
