import type { DiscoveryFeed, RequestCandidate } from '../../api/reads'
import { isAvailable } from './candidate-grid'
import { candidateKey } from './use-discovery-feed'

/** Canonical display order of cross-feed spotlight highlights. */
export const SPOTLIGHT_FEEDS: readonly DiscoveryFeed[] = [
  'trending',
  'upcoming',
  'top_rated',
  'popular',
]

export type SpotlightSlide = Readonly<{
  candidate: RequestCandidate
  feed: DiscoveryFeed
  key: string
}>

/** Prioritizes the active feed first, followed by the remaining feeds in canonical order. */
export function orderedSpotlightFeeds(activeFeed: DiscoveryFeed): readonly DiscoveryFeed[] {
  return [activeFeed, ...SPOTLIGHT_FEEDS.filter((feed) => feed !== activeFeed)]
}

/**
 * Preference tier for spotlight curation within one feed (lower is preferred).
 * Discover candidates do not carry a `requestable` flag, so this is a preference
 * heuristic favoring unowned, unrequested titles with wide backdrop art.
 */
function preferenceTier(candidate: RequestCandidate): number {
  const available = isAvailable(candidate)
  const requested = candidate.requestStatus !== null && candidate.requestStatus !== 'removed'
  if (!available && !requested) return candidate.hasBackdrop ? 0 : 1
  if (!available) return candidate.hasBackdrop ? 2 : 3
  return candidate.hasBackdrop ? 4 : 5
}

/**
 * Picks up to one unique highlight per discovery feed in canonical order.
 * Earlier feeds claim overlapping titles first so later feeds advance to their
 * next unique candidate.
 */
export function selectSpotlightSlides(
  byFeed: Readonly<Partial<Record<DiscoveryFeed, readonly RequestCandidate[]>>>,
  hideAvailable: boolean,
): readonly SpotlightSlide[] {
  const seen = new Set<string>()
  const slides: SpotlightSlide[] = []

  for (const feed of SPOTLIGHT_FEEDS) {
    const items = byFeed[feed]
    if (items === undefined || items.length === 0) continue

    let best: RequestCandidate | undefined
    let bestKey = ''
    let bestTier = Number.POSITIVE_INFINITY

    for (const item of items) {
      if (hideAvailable && isAvailable(item)) continue
      const key = candidateKey(item)
      if (seen.has(key)) continue
      const tier = preferenceTier(item)
      if (tier < bestTier) {
        best = item
        bestKey = key
        bestTier = tier
        if (tier === 0) break
      }
    }

    if (best !== undefined) {
      seen.add(bestKey)
      slides.push({ candidate: best, feed, key: bestKey })
    }
  }

  return slides
}

/** Keeps the currently displayed title stable as new feeds resolve, clamping if removed. */
export function resolveActiveSlideIndex(
  slides: readonly SpotlightSlide[],
  activeKey: string | null,
  fallbackIndex: number,
): number {
  if (slides.length === 0) return 0
  if (activeKey !== null) {
    const found = slides.findIndex((slide) => slide.key === activeKey)
    if (found !== -1) return found
  }
  return Math.max(0, Math.min(fallbackIndex, slides.length - 1))
}
