import { createFileRoute } from '@tanstack/react-router'

import { movedTo } from '../routing/moved'

// Automatic search is a panel of Indexers, as Sonarr's Indexers › Options
// holds RSS sync.
export const Route = createFileRoute('/settings/search-sweep')(movedTo('/settings/indexers'))
