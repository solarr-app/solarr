import { createFileRoute } from '@tanstack/react-router'

import { movedTo } from '../routing/moved'

// Media naming is a panel of Media management, as in Sonarr and Radarr.
export const Route = createFileRoute('/settings/naming')(movedTo('/settings/media-management'))
