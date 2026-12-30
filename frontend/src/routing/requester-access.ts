/**
 * What a Requester may open (issue #106). The web app is closed to that role by
 * default: a route answers it with the ordinary not-found page unless it says
 * `staticData.requester`, and this is the one place that decides.
 */

import { notFound, rootRouteId, type AnyRouter } from '@tanstack/react-router'
import type { StaticDataRouteOption } from '@tanstack/react-router'

import { isRequester, isSignedIn, sessionKey, sessionQuery, type Session } from '../api/queries'
import type { RouterContext } from '../router'

type Matched = readonly { routeId: string; staticData: StaticDataRouteOption }[]

/** Whether this signed-in Requester meets a host whose requests are switched off. */
export function isRequesterBlockedOff(session: Session, matches: Matched): boolean {
  if (!isSignedIn(session) || !isRequester(session) || session.requestsEnabled) return false
  const page = matches.at(-1)
  return page?.routeId !== '/preferences' && page?.routeId !== '/login'
}

/** Whether the page these matches end on is not this reader's to see. */
export function isClosedTo(session: Session, matches: Matched): boolean {
  const page = matches.at(-1)
  // An unknown address is not found anyway; signing in is its own gate.
  if (
    !isSignedIn(session) ||
    page === undefined ||
    page.routeId === rootRouteId ||
    page.routeId === '/login'
  ) {
    return false
  }
  if (isRequester(session)) {
    if (!session.requestsEnabled) return page.routeId !== '/preferences'
    return page.staticData.requester !== true
  }
  if (page.staticData.requesterOnly === true) return true
  if (!session.requestsEnabled && page.staticData.permission === 'requests.view') return true
  return (
    page.staticData.permission !== undefined &&
    !session.permissions.includes(page.staticData.permission)
  )
}

/**
 * Where signing in leads: the address asked for, or the start page where that is
 * a page a Requester may not open, as after being made one.
 */
export function landingFor(router: AnyRouter, session: Session, target: string): string {
  if (!isRequester(session)) return target
  const { pathname } = new URL(target, 'http://solarr.invalid')
  return isClosedTo(session, router.matchRoutes(pathname, {})) ? '/' : target
}

/** What the check reads of a `beforeLoad`'s argument. */
type Loading = { matches: Matched; context: RouterContext }

const closed = new WeakSet<object>()

/**
 * Put the check in front of every non-root route, before its loader and its chunk.
 *
 * It goes on every route below the root rather than on the root: the first load
 * hydrates the prerendered shell, whose root is already loaded, so the root's
 * `beforeLoad` does not run for a pasted link or a reload. Wrapping every
 * descendant also covers child routes under marked layouts.
 */
export function closeToRequesters(router: AnyRouter): void {
  for (const route of Object.values(router.routesById)) {
    if (route.id === rootRouteId || closed.has(route)) continue
    closed.add(route)
    const own = route.options.beforeLoad as ((args: Loading) => unknown) | undefined
    route.options.beforeLoad = (args: Loading) => {
      const admit = (session: Session) => {
        // The root's not-found, so that the shell stands around it.
        if (isClosedTo(session, args.matches)) throw notFound({ routeId: rootRouteId })
        return own?.(args)
      }
      const { queryClient } = args.context
      const known = queryClient.getQueryData<Session>(sessionKey)
      if (known !== undefined) return admit(known)
      // A host that does not answer has refused nobody; the shell says so.
      return queryClient.ensureQueryData(sessionQuery()).then(admit, () => own?.(args))
    }
  }
}
