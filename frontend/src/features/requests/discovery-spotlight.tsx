import { type QueryClient, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'

import { requestableBackdropUrl, requestablePosterUrl } from '../../api/artwork'
import { DISCOVER_STALE_MS, discoverRequestableQuery } from '../../api/queries'
import type { DiscoveryFeed, RequestCandidate } from '../../api/reads'
import { reducedMotionQuery } from '../../design/appearance'
import { useMediaQuery } from '../../design/use-media-query'
import { kindLabel } from '../../i18n/host-words'
import { useTranslate } from '../../i18n/i18n-context'
import type { RequestsSearch } from '../../routing/state'
import { Fact, FactLine, Icon, Poster } from '../../ui'
import { feedLabelKeys } from './discovery-feed'
import { primaryLinkClass, Rating, RequestTitleLink } from './request-cells'
import { TitleStateBadge } from './request-status'
import {
  orderedSpotlightFeeds,
  resolveActiveSlideIndex,
  selectSpotlightSlides,
  type SpotlightSlide,
} from './spotlight-slides'
import { operatorOverlayKey, useOperatorOverlay } from './use-operator-overlay'

const SPOTLIGHT_INTERVAL_MS = 8_000

// One height tall enough for a two-line heading, eyebrow, facts, two-line overview,
// and controls so rotating slides never shifts the feed pills or grid below.
const frameClass = 'min-h-64 rounded-lg border border-border bg-surface-raised'

type TurnDirection = 'next' | 'prev'
type FeedFetchState = 'fetching' | 'needs-fetch' | 'settled'

function feedFetchState(queryClient: QueryClient, queryKey: readonly unknown[]): FeedFetchState {
  const query = queryClient.getQueryCache().find({ queryKey })
  if (query === undefined) return 'needs-fetch'
  if (query.state.fetchStatus === 'fetching') return 'fetching'
  if (query.state.status === 'error') return 'settled'
  if (query.state.status === 'pending') return 'needs-fetch'
  if (query.state.isInvalidated || query.isStaleByTime(DISCOVER_STALE_MS)) return 'needs-fetch'
  return 'settled'
}

/**
 * Cross-feed highlights: one unique pick from each discovery feed, warmed one
 * feed at a time after the active feed settles so the 4-slot metadata provider
 * pool is never saturated — across cold loads, stale remounts, and invalidations.
 * Everything shown comes with the feeds: turning slides never reads title details.
 */
export function DiscoverySpotlight({
  activeFeed,
  from,
  hideAvailable,
  kinds,
  scope,
}: Readonly<{
  activeFeed: DiscoveryFeed
  from: RequestsSearch
  hideAvailable: boolean
  kinds: readonly string[]
  scope?: string
}>) {
  const t = useTranslate()
  const queryClient = useQueryClient()
  const fetchOrder = orderedSpotlightFeeds(activeFeed)

  const optTrending = discoverRequestableQuery(kinds, 'trending', 1, scope)
  const optUpcoming = discoverRequestableQuery(kinds, 'upcoming', 1, scope)
  const optTopRated = discoverRequestableQuery(kinds, 'top_rated', 1, scope)
  const optPopular = discoverRequestableQuery(kinds, 'popular', 1, scope)
  const optionsByFeed = {
    popular: optPopular,
    top_rated: optTopRated,
    trending: optTrending,
    upcoming: optUpcoming,
  } as const

  const states: Record<DiscoveryFeed, FeedFetchState> = {
    popular: feedFetchState(queryClient, optPopular.queryKey),
    top_rated: feedFetchState(queryClient, optTopRated.queryKey),
    trending: feedFetchState(queryClient, optTrending.queryKey),
    upcoming: feedFetchState(queryClient, optUpcoming.queryKey),
  }

  const activeCached = queryClient.getQueryData(optionsByFeed[activeFeed].queryKey)
  const activeIsSearchOnly =
    activeCached !== undefined &&
    activeCached.items.length === 0 &&
    activeCached.unsupportedKinds.length > 0 &&
    activeCached.unavailableKinds.length === 0

  // Keep only the active feed and at most one background feed enabled at a time.
  // Once a background feed settles, disabling it prevents invalidateQueries() from
  // firing all four feeds concurrently; the observer still sees stale transitions.
  const anyFetching = Object.values(states).some((state) => state === 'fetching')
  const nextBackground =
    !activeIsSearchOnly && !anyFetching && states[activeFeed] === 'settled'
      ? fetchOrder.slice(1).find((feed) => states[feed] === 'needs-fetch')
      : undefined

  const enabledFor = (feed: DiscoveryFeed) =>
    feed === activeFeed || states[feed] === 'fetching' || feed === nextBackground

  const tracked: ('data' | 'fetchStatus' | 'isStale' | 'status')[] = [
    'data',
    'status',
    'fetchStatus',
    'isStale',
  ]
  const qTrending = useQuery({
    ...optTrending,
    enabled: enabledFor('trending'),
    notifyOnChangeProps: tracked,
  })
  const qUpcoming = useQuery({
    ...optUpcoming,
    enabled: enabledFor('upcoming'),
    notifyOnChangeProps: tracked,
  })
  const qTopRated = useQuery({
    ...optTopRated,
    enabled: enabledFor('top_rated'),
    notifyOnChangeProps: tracked,
  })
  const qPopular = useQuery({
    ...optPopular,
    enabled: enabledFor('popular'),
    notifyOnChangeProps: tracked,
  })

  const slides = useMemo(() => {
    const byFeed: Partial<Record<DiscoveryFeed, readonly RequestCandidate[]>> = {}
    if (qTrending.data !== undefined) byFeed.trending = qTrending.data.items
    if (qUpcoming.data !== undefined) byFeed.upcoming = qUpcoming.data.items
    if (qTopRated.data !== undefined) byFeed.top_rated = qTopRated.data.items
    if (qPopular.data !== undefined) byFeed.popular = qPopular.data.items
    return selectSpotlightSlides(byFeed, hideAvailable)
  }, [hideAvailable, qPopular.data, qTopRated.data, qTrending.data, qUpcoming.data])
  const slideCandidates = useMemo(() => slides.map((one) => one.candidate), [slides])
  const operatorTargets = useOperatorOverlay(slideCandidates)
  const anyPending =
    states[activeFeed] !== 'settled' ||
    (!activeIsSearchOnly && fetchOrder.slice(1).some((feed) => states[feed] !== 'settled'))

  const [selection, setSelection] = useState<
    Readonly<{ fallbackIndex: number; key: string | null }>
  >({ fallbackIndex: 0, key: null })
  const [direction, setDirection] = useState<TurnDirection>('next')
  const [hasTurned, setHasTurned] = useState(false)
  const [resetNonce, setResetNonce] = useState(0)
  const [announcement, setAnnouncement] = useState('')
  const [userPaused, setUserPaused] = useState(false)
  const [hovered, setHovered] = useState(false)
  const [focused, setFocused] = useState(false)
  const [pageHidden, setPageHidden] = useState(
    () => typeof document !== 'undefined' && document.visibilityState === 'hidden',
  )
  const reducedMotion = useMediaQuery(reducedMotionQuery)

  useEffect(() => {
    if (typeof document === 'undefined') return
    const onVisibility = () => setPageHidden(document.visibilityState === 'hidden')
    document.addEventListener('visibilitychange', onVisibility)
    return () => document.removeEventListener('visibilitychange', onVisibility)
  }, [])

  const index = resolveActiveSlideIndex(slides, selection.key, selection.fallbackIndex)
  const slide = slides[index]
  const activeSlideKey = slide?.key ?? null

  const slidesRef = useRef(slides)
  slidesRef.current = slides
  const indexRef = useRef(index)
  indexRef.current = index

  // Lock the active slide's key once rendered so arriving feeds never jump the title.
  useEffect(() => {
    if (activeSlideKey === null) return
    if (selection.key !== activeSlideKey || selection.fallbackIndex !== index) {
      setSelection({ fallbackIndex: index, key: activeSlideKey })
    }
  }, [activeSlideKey, index, selection.fallbackIndex, selection.key])

  const isRotating =
    slides.length >= 2 && !userPaused && !hovered && !focused && !pageHidden && !reducedMotion

  // Depend only on primitive keys so unrelated parent rerenders never restart the 8s timer.
  // Automatic rotation stays silent in the polite live region so screen readers are undisturbed.
  useEffect(() => {
    if (!isRotating || activeSlideKey === null) return
    const timer = setTimeout(() => {
      const currentSlides = slidesRef.current
      if (currentSlides.length < 2) return
      const nextIndex = (indexRef.current + 1) % currentSlides.length
      const nextSlide = currentSlides[nextIndex]
      if (nextSlide === undefined) return
      setDirection('next')
      setHasTurned(true)
      setSelection({ fallbackIndex: nextIndex, key: nextSlide.key })
    }, SPOTLIGHT_INTERVAL_MS)
    return () => clearTimeout(timer)
  }, [activeSlideKey, isRotating, resetNonce, slides.length])

  if (slides.length === 0) {
    return anyPending ? <div aria-hidden="true" className={frameClass} /> : null
  }
  if (slide === undefined) return null

  const { candidate, feed } = slide
  const { hasBackdrop, hasPoster, holding, namespace, overview, rating, requestStatus } = candidate
  const { title, value, year } = candidate
  const operatorTarget = operatorTargets.get(operatorOverlayKey(candidate.kind, namespace, value))

  const selectManual = (nextIndex: number, turnDirection: TurnDirection) => {
    const nextSlide = slides[nextIndex]
    if (nextSlide === undefined) return
    setDirection(turnDirection)
    setHasTurned(true)
    setResetNonce((count) => count + 1)
    setSelection({ fallbackIndex: nextIndex, key: nextSlide.key })
    setAnnouncement(
      t('requests.spotlight.announced', {
        feed: t(feedLabelKeys[nextSlide.feed]),
        title: nextSlide.candidate.title,
      }),
    )
  }

  const turn = (by: number) => {
    const nextIndex = (index + by + slides.length) % slides.length
    selectManual(nextIndex, by < 0 ? 'prev' : 'next')
  }

  const choose = (position: number) => {
    if (position === index) {
      setResetNonce((count) => count + 1)
      return
    }
    selectManual(position, position < index ? 'prev' : 'next')
  }

  const enterClass = hasTurned
    ? direction === 'prev'
      ? 'animate-spotlight-enter-prev'
      : 'animate-spotlight-enter-next'
    : ''

  return (
    <section
      aria-label={t('requests.spotlight.title')}
      className={`${frameClass} relative isolate grid overflow-hidden`}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setFocused(false)
      }}
      onFocus={() => setFocused(true)}
      onPointerEnter={() => setHovered(true)}
      onPointerLeave={() => setHovered(false)}
    >
      <p aria-live="polite" className="sr-only">
        {announcement}
      </p>
      <SpotlightArt
        reducedMotion={reducedMotion}
        src={hasBackdrop ? requestableBackdropUrl(candidate.kind, namespace, value) : null}
      />
      <div className="grid grid-cols-[auto_minmax(0,1fr)] gap-4 p-4 @2xl:gap-5 @2xl:p-5">
        <span
          aria-hidden="true"
          className={`w-20 self-center @2xl:w-32 ${enterClass}`.trimEnd()}
          data-spotlight-animated=""
          key={`poster:${slide.key}`}
        >
          <Poster
            alt={title}
            aspect={candidate.coverAspect}
            className="shadow-overlay"
            size="fill"
            src={hasPoster ? requestablePosterUrl(candidate.kind, namespace, value) : null}
          />
        </span>
        <div className="flex min-w-0 flex-col gap-3">
          <div
            className={`grid gap-1.5 @2xl:max-w-[34rem] ${enterClass}`.trimEnd()}
            data-spotlight-animated=""
            key={`content:${slide.key}`}
          >
            <div className="flex min-h-5 flex-wrap items-baseline gap-x-2 gap-y-1">
              <span className="text-label font-medium uppercase tracking-wide text-fg-secondary">
                {t(feedLabelKeys[feed])}
              </span>
              <TitleStateBadge
                holding={holding}
                operatorTarget={operatorTarget}
                requestStatus={requestStatus}
              />
            </div>
            <h2 className="line-clamp-2 text-heading text-fg">
              {title}{' '}
              {year === null ? null : (
                <span className="font-normal tabular-nums text-fg-muted">{year}</span>
              )}
            </h2>
            <FactLine className="tabular-nums">
              <Fact>{kindLabel(t, candidate.kind)}</Fact>
              {rating === null || rating <= 0 ? null : (
                <Fact>
                  <Rating value={rating} />
                </Fact>
              )}
            </FactLine>
            {overview.length === 0 ? null : (
              <p className="line-clamp-2 text-body text-fg">{overview}</p>
            )}
          </div>
          <div className="mt-auto flex flex-wrap items-center justify-between gap-2">
            <RequestTitleLink className={primaryLinkClass} from={from} title={candidate}>
              {t('requests.spotlight.details')}
            </RequestTitleLink>
            {slides.length < 2 ? null : (
              <SpotlightTurner
                index={index}
                isRotating={isRotating}
                onChoose={choose}
                onTogglePause={() => setUserPaused((paused) => !paused)}
                onTurn={turn}
                resetNonce={resetNonce}
                slides={slides}
                userPaused={userPaused}
              />
            )}
          </div>
        </div>
      </div>
    </section>
  )
}

// Where the row is too narrow for arrows, pause/play and the dots remain reachable.
const turnClass =
  'hidden size-8 cursor-pointer items-center justify-center rounded-full text-fg-secondary hover:bg-surface-sunken hover:text-fg @2xl:flex'
const pauseClass =
  'flex size-8 cursor-pointer items-center justify-center rounded-full text-fg-secondary hover:bg-surface-sunken hover:text-fg'

function SpotlightTurner({
  index,
  isRotating,
  onChoose,
  onTogglePause,
  onTurn,
  resetNonce,
  slides,
  userPaused,
}: Readonly<{
  index: number
  isRotating: boolean
  onChoose: (index: number) => void
  onTogglePause: () => void
  onTurn: (by: number) => void
  resetNonce: number
  slides: readonly SpotlightSlide[]
  userPaused: boolean
}>) {
  const t = useTranslate()
  return (
    <div className="flex items-center rounded-full border border-border bg-surface-raised p-0.5">
      <button
        aria-label={t(userPaused ? 'requests.spotlight.play' : 'requests.spotlight.pause')}
        aria-pressed={userPaused}
        className={pauseClass}
        onClick={onTogglePause}
        type="button"
      >
        <Icon className="size-3.5" filled={userPaused} name={userPaused ? 'play' : 'pause'} />
      </button>
      <button
        aria-label={t('requests.spotlight.previous')}
        className={turnClass}
        onClick={() => onTurn(-1)}
        type="button"
      >
        <Icon className="size-4 rotate-180 rtl:rotate-0" name="chevron" />
      </button>
      {slides.map((one, position) => {
        const isCurrent = position === index
        return (
          <button
            aria-current={isCurrent ? 'true' : undefined}
            aria-label={t('requests.spotlight.show', { title: one.candidate.title })}
            className="group flex size-6 cursor-pointer items-center justify-center rounded-full"
            key={one.key}
            onClick={() => onChoose(position)}
            type="button"
          >
            <span
              className={[
                'relative h-2 overflow-hidden rounded-full transition-[width,background-color] ease-standard',
                'duration-[var(--solarr-duration-fast)]',
                isCurrent
                  ? isRotating
                    ? 'w-6 bg-border-control/50'
                    : 'w-4 bg-accent'
                  : 'w-2 bg-border-control group-hover:bg-fg-secondary',
              ].join(' ')}
            >
              {isCurrent && isRotating ? (
                <span
                  className="absolute inset-0 origin-left rounded-full bg-accent rtl:origin-right"
                  data-spotlight-animated=""
                  key={`progress:${one.key}:${resetNonce}`}
                  style={{
                    animation: `solarr-spotlight-progress ${SPOTLIGHT_INTERVAL_MS}ms linear forwards`,
                  }}
                />
              ) : null}
            </span>
          </button>
        )
      })}
      <button
        aria-label={t('requests.spotlight.next')}
        className={turnClass}
        onClick={() => onTurn(1)}
        type="button"
      >
        <Icon className="size-4 rtl:rotate-180" name="chevron" />
      </button>
    </div>
  )
}

/** Wide art behind the words, waiting for incoming art to load before crossfading. */
function SpotlightArt({
  reducedMotion,
  src,
}: Readonly<{ reducedMotion: boolean; src: string | null }>) {
  const [state, setState] = useState<
    Readonly<{ current: string | null; failed: boolean; loaded: boolean; previous: string | null }>
  >({ current: src, failed: false, loaded: false, previous: null })

  if (src !== state.current) {
    setState({
      current: src,
      failed: false,
      loaded: false,
      previous: !state.failed && state.loaded ? state.current : state.previous,
    })
  }

  const showCurrent = state.current !== null && !state.failed
  const showPrevious = showCurrent && state.previous !== null && state.previous !== state.current
  if (!showCurrent) return null

  const markLoaded = (loadedSrc: string | null) =>
    setState((current) => {
      if (current.current !== loadedSrc || current.loaded) return current
      return reducedMotion
        ? { ...current, loaded: true, previous: null }
        : { ...current, loaded: true }
    })

  return (
    <div
      aria-hidden="true"
      className="absolute inset-y-0 end-0 -z-10 w-full @2xl:w-3/4"
      data-spotlight-art=""
    >
      {showPrevious ? (
        <img
          alt=""
          className="absolute inset-0 size-full object-cover object-[50%_25%]"
          decoding="async"
          src={state.previous ?? undefined}
        />
      ) : null}
      <img
        alt=""
        className={[
          'absolute inset-0 size-full object-cover object-[50%_25%]',
          showPrevious ? (state.loaded ? 'animate-spotlight-fade' : 'opacity-0') : '',
        ]
          .join(' ')
          .trimEnd()}
        data-spotlight-animated=""
        decoding="async"
        key={state.current}
        onAnimationEnd={() =>
          setState((current) =>
            current.current === src && current.loaded ? { ...current, previous: null } : current,
          )
        }
        onError={() =>
          setState((current) =>
            current.current === src ? { ...current, failed: true, previous: null } : current,
          )
        }
        onLoad={() => markLoaded(src)}
        ref={(img) => {
          if (img !== null && img.complete && img.naturalWidth > 0) markLoaded(src)
        }}
        src={state.current ?? undefined}
      />
      {/* Solid under the words, whatever the art; the rest shows it. */}
      <div
        className={[
          'absolute inset-0 bg-surface-raised/88',
          '@2xl:bg-transparent @2xl:bg-linear-to-r @2xl:rtl:bg-linear-to-l',
          '@2xl:from-surface-raised @2xl:from-10% @2xl:to-surface-raised/60',
          '@5xl:via-surface-raised/85 @5xl:via-50% @5xl:to-surface-raised/15 @5xl:to-95%',
        ].join(' ')}
      />
    </div>
  )
}
