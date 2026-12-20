import { useEffect, useState } from 'react'

/**
 * False on the prerendered render and on the browser's first one, true after.
 *
 * What React compares against prerendered markup is the render before the
 * first effect, so a value that flips in an effect is a value the prerender and
 * the hydration agree on. That is what makes it safe for anything
 * route-dependent: the prerendered shell is one document serving every route,
 * so any route's text in it is text another route contradicts — and a
 * contradiction makes React throw the tree away and re-render it on every load.
 */
export function useHydrated(): boolean {
  const [hydrated, setHydrated] = useState(false)
  useEffect(() => setHydrated(true), [])
  return hydrated
}
