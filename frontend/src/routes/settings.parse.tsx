import { createFileRoute } from '@tanstack/react-router'

import { movedTo } from '../routing/moved'

// Parse a release configures nothing; it is a System tool now.
export const Route = createFileRoute('/settings/parse')(movedTo('/system/parse'))
