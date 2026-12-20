import { useIsFetching, type Query } from '@tanstack/react-query'
import { useRouterState } from '@tanstack/react-router'
import { useEffect, useState } from 'react'

import { useTranslate } from '../i18n/i18n-context'
import {
  IndeterminateBar,
  LOADER_DELAY_MS,
  SolarrMark,
  useLoaderDelay,
  useReducedMotion,
} from '../ui'

/**
 * How long the bar stays after the last read answers, so a read that starts
 * the next one (a page, then its details) keeps one bar rather than blinking
 * off and waiting the delay again.
 */
const ROUTE_PROGRESS_LINGER_MS = 200

/**
 * A read the page on screen is waiting for and has never had an answer to.
 * A prefetch nobody is watching (a hovered link) is not one, nor is a search
 * the person started that marks itself `meta: { routeProgress: false }`: it
 * shows its own pending state beside its control.
 */
function isFirstRead(query: Query): boolean {
  return (
    query.state.status === 'pending' &&
    query.getObserversCount() > 0 &&
    query.meta?.['routeProgress'] !== false
  )
}

/**
 * The thin bar along the top of the page while a navigation is under way: the
 * route itself is still resolving, or the page has first reads in flight.
 * Background refreshes of data already on screen are not counted, so a polling
 * page does not keep the bar running.
 *
 * Decoration: the page's own pending state is the announced one. It waits
 * `LOADER_DELAY_MS` like every loader, and is absent for less motion.
 */
export function RouteProgress() {
  const navigating = useRouterState({ select: (state) => state.status === 'pending' })
  const firstReads = useIsFetching({ predicate: isFirstRead })
  const busy = navigating || firstReads > 0
  const [shown, setShown] = useState(false)
  useEffect(() => {
    if (busy === shown) return
    const timer = setTimeout(
      () => setShown(busy),
      busy ? LOADER_DELAY_MS : ROUTE_PROGRESS_LINGER_MS,
    )
    return () => clearTimeout(timer)
  }, [busy, shown])
  const still = useReducedMotion()
  if (!shown || still) return null
  return (
    <div className="pointer-events-none fixed inset-x-0 top-0 z-50" data-route-progress="">
      <IndeterminateBar />
    </div>
  )
}

/**
 * The first-load splash while the host has not yet said who this reader is:
 * the mark, the name and a moving bar, covering the empty frame. It waits
 * `LOADER_DELAY_MS` so a session that answers at once shows no splash, and the
 * wait itself is announced from the start.
 */
export function SessionSplash() {
  const t = useTranslate()
  const shown = useLoaderDelay()
  return (
    <>
      {/* No page has named itself yet, and the shell draws no heading over
          the splash, so the splash carries the one h1 every state has. */}
      <h1 className="sr-only">{t('brand.name')}</h1>
      <div
        className={shown ? 'fixed inset-0 z-50 grid place-items-center bg-surface p-4' : 'sr-only'}
        data-session-splash={shown || undefined}
        role="status"
      >
        <div className="grid w-48 max-w-full justify-items-center gap-4">
          {shown ? <SolarrMark className="size-14" /> : null}
          <span className={shown ? 'text-title text-fg' : undefined}>{t('session.pending')}</span>
          {shown ? <IndeterminateBar className="w-full" /> : null}
        </div>
      </div>
    </>
  )
}
