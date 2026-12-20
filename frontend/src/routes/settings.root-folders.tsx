import { createFileRoute } from '@tanstack/react-router'

import { movedTo } from '../routing/moved'

// Root folders are a panel of Media management, as in Sonarr and Radarr.
export const Route = createFileRoute('/settings/root-folders')(
  movedTo('/settings/media-management'),
)
