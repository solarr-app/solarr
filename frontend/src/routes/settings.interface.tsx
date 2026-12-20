import { createFileRoute } from '@tanstack/react-router'

import { movedTo } from '../routing/moved'

// Every role's own preferences left administrator Settings.
export const Route = createFileRoute('/settings/interface')(movedTo('/preferences'))
