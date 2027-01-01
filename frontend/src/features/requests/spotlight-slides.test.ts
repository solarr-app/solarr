import { expect, test } from 'vite-plus/test'

import type { RequestCandidate } from '../../api/reads'
import {
  orderedSpotlightFeeds,
  resolveActiveSlideIndex,
  selectSpotlightSlides,
} from './spotlight-slides'

function makeCandidate(title: string, overrides: Partial<RequestCandidate> = {}): RequestCandidate {
  return {
    abridged: null,
    authors: [],
    coverAspect: 'poster',
    hasBackdrop: false,
    hasPoster: true,
    holding: null,
    kind: 'movie',
    namespace: 'tmdb',
    narrators: [],
    originalTitle: title,
    overview: `About ${title}.`,
    rating: 8.1,
    requestStatus: null,
    title,
    value: title.toLowerCase().replaceAll(/\s+/g, '-'),
    year: 2026,
    ...overrides,
  }
}

const availableHolding = { files: 1, items: 1, soFar: false, status: 'available' as const }

test('orderedSpotlightFeeds prioritizes the active feed followed by canonical feed order', () => {
  expect(orderedSpotlightFeeds('trending')).toEqual([
    'trending',
    'upcoming',
    'top_rated',
    'popular',
  ])
  expect(orderedSpotlightFeeds('popular')).toEqual(['popular', 'trending', 'upcoming', 'top_rated'])
  expect(orderedSpotlightFeeds('upcoming')).toEqual([
    'upcoming',
    'trending',
    'top_rated',
    'popular',
  ])
  expect(orderedSpotlightFeeds('top_rated')).toEqual([
    'top_rated',
    'trending',
    'upcoming',
    'popular',
  ])
})

test('selectSpotlightSlides returns one slide per feed in canonical order regardless of arrival order', () => {
  const slides = selectSpotlightSlides(
    {
      popular: [makeCandidate('Pop Hit', { hasBackdrop: true })],
      top_rated: [makeCandidate('Classic', { hasBackdrop: true })],
      trending: [makeCandidate('Hot Now', { hasBackdrop: true })],
      upcoming: [makeCandidate('Soon', { hasBackdrop: true })],
    },
    false,
  )

  expect(slides.map((slide) => [slide.feed, slide.candidate.title])).toEqual([
    ['trending', 'Hot Now'],
    ['upcoming', 'Soon'],
    ['top_rated', 'Classic'],
    ['popular', 'Pop Hit'],
  ])
})

test('selectSpotlightSlides prefers unowned unrequested titles with backdrops across all six tiers', () => {
  const availableNoArt = makeCandidate('Tier 6 Available Plain', { holding: availableHolding })
  const availableArt = makeCandidate('Tier 5 Available Art', {
    hasBackdrop: true,
    holding: availableHolding,
  })
  const requestedNoArt = makeCandidate('Tier 4 Requested Plain', { requestStatus: 'searching' })
  const requestedArt = makeCandidate('Tier 3 Requested Art', {
    hasBackdrop: true,
    requestStatus: 'searching',
  })
  const openNoArt = makeCandidate('Tier 2 Open Plain')
  const openArt = makeCandidate('Tier 1 Open Art', { hasBackdrop: true })

  expect(
    selectSpotlightSlides(
      {
        trending: [availableNoArt, availableArt, requestedNoArt, requestedArt, openNoArt, openArt],
      },
      false,
    )[0]?.candidate.title,
  ).toBe('Tier 1 Open Art')

  expect(
    selectSpotlightSlides(
      { trending: [availableNoArt, availableArt, requestedNoArt, requestedArt, openNoArt] },
      false,
    )[0]?.candidate.title,
  ).toBe('Tier 2 Open Plain')

  expect(
    selectSpotlightSlides(
      { trending: [availableNoArt, availableArt, requestedNoArt, requestedArt] },
      false,
    )[0]?.candidate.title,
  ).toBe('Tier 3 Requested Art')

  expect(
    selectSpotlightSlides({ trending: [availableNoArt, availableArt, requestedNoArt] }, false)[0]
      ?.candidate.title,
  ).toBe('Tier 4 Requested Plain')

  expect(
    selectSpotlightSlides({ trending: [availableNoArt, availableArt] }, false)[0]?.candidate.title,
  ).toBe('Tier 5 Available Art')

  expect(selectSpotlightSlides({ trending: [availableNoArt] }, false)[0]?.candidate.title).toBe(
    'Tier 6 Available Plain',
  )
})

test('selectSpotlightSlides preserves feed rank within the same preference tier', () => {
  const first = makeCandidate('First Open', { hasBackdrop: true })
  const second = makeCandidate('Second Open', { hasBackdrop: true })
  const slides = selectSpotlightSlides({ trending: [first, second] }, false)

  expect(slides.map((slide) => slide.candidate.title)).toEqual(['First Open'])
})

test('selectSpotlightSlides excludes available titles completely when hideAvailable is true', () => {
  const held = makeCandidate('Already Owned', { hasBackdrop: true, holding: availableHolding })
  const open = makeCandidate('Still Wanted', { hasBackdrop: true })

  expect(selectSpotlightSlides({ trending: [held], upcoming: [open] }, true)).toMatchObject([
    { candidate: { title: 'Still Wanted' }, feed: 'upcoming' },
  ])
  expect(selectSpotlightSlides({ trending: [held] }, true)).toEqual([])
})

test('selectSpotlightSlides deduplicates overlapping feeds and collapses identical catalogs to one slide', () => {
  const shared = makeCandidate('Overlap', { hasBackdrop: true })
  const nextPop = makeCandidate('Runner Up', { hasBackdrop: true })

  const deduped = selectSpotlightSlides(
    {
      popular: [shared, nextPop],
      trending: [shared],
    },
    false,
  )
  expect(deduped.map((slide) => [slide.feed, slide.candidate.title])).toEqual([
    ['trending', 'Overlap'],
    ['popular', 'Runner Up'],
  ])

  const identical = selectSpotlightSlides(
    {
      popular: [shared],
      top_rated: [shared],
      trending: [shared],
      upcoming: [shared],
    },
    false,
  )
  expect(identical.map((slide) => [slide.feed, slide.candidate.title])).toEqual([
    ['trending', 'Overlap'],
  ])
})

test('resolveActiveSlideIndex preserves active slide identity across feed arrivals and clamps on removal', () => {
  const slideA = {
    candidate: makeCandidate('Alpha', { hasBackdrop: true }),
    feed: 'trending' as const,
    key: 'movie:tmdb:alpha',
  }
  const slideB = {
    candidate: makeCandidate('Beta', { hasBackdrop: true }),
    feed: 'popular' as const,
    key: 'movie:tmdb:beta',
  }
  const slideC = {
    candidate: makeCandidate('Gamma', { hasBackdrop: true }),
    feed: 'upcoming' as const,
    key: 'movie:tmdb:gamma',
  }

  expect(resolveActiveSlideIndex([], 'movie:tmdb:alpha', 2)).toBe(0)
  expect(resolveActiveSlideIndex([slideA, slideB], null, 0)).toBe(0)
  // Beta shifted from index 0 to index 1 when Alpha arrived ahead of it: keep Beta visible.
  expect(resolveActiveSlideIndex([slideA, slideB, slideC], 'movie:tmdb:beta', 0)).toBe(1)
  // Active slide removed by hideAvailable: clamp fallbackIndex into surviving slides.
  expect(resolveActiveSlideIndex([slideA, slideC], 'movie:tmdb:beta', 2)).toBe(1)
  expect(resolveActiveSlideIndex([slideA, slideC], 'movie:tmdb:beta', 0)).toBe(0)
})
