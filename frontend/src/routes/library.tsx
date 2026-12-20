import { createFileRoute } from '@tanstack/react-router'

/**
 * The library section.
 *
 * A parent route with no page of its own, so that a target's own route is a
 * child of it rather than something the list has to render. A route with a
 * component and children would render the list and never reach the child,
 * which is what a deep link to one title used to do.
 */
export const Route = createFileRoute('/library')({})
