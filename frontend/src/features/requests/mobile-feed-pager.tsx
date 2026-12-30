import { type KeyboardEvent, type ReactNode, useId, useLayoutEffect, useRef, useState } from 'react'

import type { DiscoveryFeed } from '../../api/reads'
import { useTranslate } from '../../i18n/i18n-context'
import { Button, Icon, useReducedMotion } from '../../ui'

export type MobileFeedPagerProps = {
  feeds: readonly Readonly<{ feed: DiscoveryFeed; label: string }>[]
  activeFeed: DiscoveryFeed
  onChangeFeed: (feed: DiscoveryFeed) => void
  /** One feed's content; `isNear` is the open feed and what a swipe reaches next. */
  renderPane: (feed: DiscoveryFeed, isNear: boolean) => ReactNode
}

/** How far below the top of the open pane the reader is, for a pane swiped in beside it. */
const offsetProperty = '--feed-offset'

/** Without `scrollend`, how long a scroll must rest before it counts as settled. */
const SETTLE_MS = 150

/**
 * Feeds side by side, turned by swiping or by their tabs. The browser's own
 * scroll snapping moves the panes; this follows it with the tab underline and
 * reports the feed it comes to rest on.
 *
 * The page scrolls, not the panes, so each pane keeps the shell's behaviour. A
 * pane that is not open takes no height and is inert.
 */
export function MobileFeedPager({
  activeFeed,
  feeds,
  onChangeFeed,
  renderPane,
}: Readonly<MobileFeedPagerProps>) {
  const t = useTranslate()
  const id = useId()
  const reducedMotion = useReducedMotion()
  const tabs = useRef<HTMLDivElement>(null)
  const indicator = useRef<HTMLSpanElement>(null)
  const panes = useRef<HTMLDivElement>(null)
  // The pane a tab press is on its way to: rests before it are not choices.
  const heading = useRef<number | null>(null)
  const settling = useRef<ReturnType<typeof setTimeout>>(undefined)
  const [hint, setHint] = useSwipeHint()
  const activeIndex = feeds.findIndex(({ feed }) => feed === activeFeed)
  const next = feeds[activeIndex + 1]

  const tabAt = (index: number) =>
    tabs.current?.querySelectorAll<HTMLElement>('[role="tab"]')[index]

  const follow = () => {
    const pager = panes.current
    if (pager === null || indicator.current === null) return
    const position = positionOf(pager, activeIndex)
    const from = tabAt(Math.floor(position))
    const to = tabAt(Math.ceil(position)) ?? from
    if (from === undefined || to === undefined) return
    const part = position - Math.floor(position)
    const between = (a: number, b: number) => a + (b - a) * part
    const left = between(from.offsetLeft, to.offsetLeft)
    const width = between(from.offsetWidth, to.offsetWidth)
    indicator.current.style.transform = `translateX(${left}px)`
    indicator.current.style.width = `${width}px`
    // Where the tabs do not all fit, the one under way stays in view.
    const bar = tabs.current
    if (bar !== null && bar.scrollWidth > bar.clientWidth) {
      bar.scrollLeft = left + width / 2 - bar.clientWidth / 2
    }
  }

  /** How far the open pane has been scrolled under the tabs. */
  const depth = () => {
    const pager = panes.current
    const bar = tabs.current
    if (pager === null || bar === null) return 0
    return Math.max(0, bar.getBoundingClientRect().bottom - pager.getBoundingClientRect().top)
  }

  const settle = () => {
    clearTimeout(settling.current)
    const pager = panes.current
    if (pager === null) return
    const index = Math.round(positionOf(pager, activeIndex))
    if (heading.current !== null) {
      if (index !== heading.current) return
      heading.current = null
    }
    const rested = feeds[index]
    if (rested === undefined || index === activeIndex) {
      pager.style.removeProperty(offsetProperty)
      return
    }
    setHint(false)
    onChangeFeed(rested.feed)
  }

  const release = () => {
    heading.current = null
  }

  const onScroll = () => {
    const pager = panes.current
    if (pager === null) return
    if (heading.current === null && pager.style.getPropertyValue(offsetProperty) === '') {
      pager.style.setProperty(offsetProperty, `${depth()}px`)
    }
    follow()
    if (!('onscrollend' in globalThis)) {
      clearTimeout(settling.current)
      settling.current = setTimeout(settle, SETTLE_MS)
    }
  }

  // Before paint, so a feed opened by its address is not seen sliding in, and a
  // resized window keeps its pane.
  const align = () => {
    const pager = panes.current
    if (pager === null || pager.clientWidth === 0) return
    heading.current = null
    pager.scrollLeft = leftOf(pager, activeIndex)
    follow()
  }
  const alignNow = useRef(align)
  useLayoutEffect(() => {
    alignNow.current = align
  })
  useLayoutEffect(() => {
    alignNow.current()
    const pager = panes.current
    if (pager === null || typeof ResizeObserver === 'undefined') return
    let width = pager.clientWidth
    const observer = new ResizeObserver(() => {
      if (pager.clientWidth === width) return
      width = pager.clientWidth
      alignNow.current()
    })
    observer.observe(pager)
    return () => {
      observer.disconnect()
      clearTimeout(settling.current)
    }
  }, [])

  const shown = useRef(activeIndex)
  useLayoutEffect(() => {
    const pager = panes.current
    if (pager === null || shown.current === activeIndex) return
    shown.current = activeIndex
    // The feed now open starts at its top, where a swipe already drew it.
    const under = depth()
    if (under > 0) globalThis.scrollBy({ behavior: 'instant', top: -under })
    pager.style.removeProperty(offsetProperty)
    if (pager.clientWidth === 0 || Math.abs(positionOf(pager, activeIndex) - activeIndex) < 0.01) {
      return
    }
    heading.current = activeIndex
    pager.scrollTo({
      behavior: reducedMotion ? 'instant' : 'smooth',
      left: leftOf(pager, activeIndex),
    })
  }, [activeIndex, reducedMotion])

  const choose = (index: number) => {
    const chosen = feeds[(index + feeds.length) % feeds.length]
    if (chosen === undefined) return
    tabAt(feeds.indexOf(chosen))?.focus({ preventScroll: true })
    if (chosen.feed !== activeFeed) onChangeFeed(chosen.feed)
  }

  const onKeyDown = (event: KeyboardEvent) => {
    const to = {
      ArrowLeft: activeIndex - 1,
      ArrowRight: activeIndex + 1,
      End: feeds.length - 1,
      Home: 0,
    }[event.key]
    if (to === undefined) return
    event.preventDefault()
    choose(to)
  }

  return (
    <div className="-mx-3 sm:-mx-4">
      <div className="sticky top-[var(--shell-bar-h,3.5rem)] z-10 bg-surface px-3 py-1.5 sm:px-4">
        <div
          aria-label={t('requests.feed.label')}
          className="relative flex items-center gap-1.5 overflow-x-auto py-0.5 [scrollbar-width:none]"
          onKeyDown={onKeyDown}
          ref={tabs}
          role="tablist"
        >
          <span
            aria-hidden="true"
            className="pointer-events-none absolute inset-y-0.5 left-0 rounded-full border border-accent bg-accent-surface"
            data-testid="feed-indicator"
            ref={indicator}
          />
          {feeds.map(({ feed, label }, index) => (
            <button
              aria-controls={`${id}-${feed}`}
              aria-selected={index === activeIndex}
              className={[
                'relative z-10 min-h-9 shrink-0 cursor-pointer rounded-full border px-3 text-body-sm font-medium whitespace-nowrap -outline-offset-2',
                'transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
                index === activeIndex
                  ? 'border-transparent text-accent'
                  : 'border-border-strong text-fg-secondary hover:border-fg-muted hover:text-fg',
              ].join(' ')}
              id={`${id}-${feed}-tab`}
              key={feed}
              onClick={() => choose(index)}
              role="tab"
              tabIndex={index === activeIndex ? 0 : -1}
              type="button"
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {hint && next !== undefined ? (
        <SwipeHint
          label={next.label}
          onDismiss={() => {
            setHint(false)
            tabAt(activeIndex)?.focus({ preventScroll: true })
          }}
        />
      ) : null}

      {/* Positioned, so what a card places absolutely is clipped here with it. */}
      <div
        className="relative flex min-h-[calc(100dvh-7rem)] snap-x snap-mandatory items-start overflow-x-auto overflow-y-hidden overscroll-x-contain [scrollbar-width:none]"
        data-testid="feed-pager"
        // A reader who takes over decides where it rests.
        onPointerDown={release}
        onWheel={release}
        onScroll={onScroll}
        onScrollEnd={settle}
        ref={panes}
      >
        {feeds.map(({ feed }, index) => {
          const isOpen = index === activeIndex
          return (
            <div
              aria-labelledby={`${id}-${feed}-tab`}
              className={`w-full shrink-0 snap-start snap-always px-3 pt-4 pb-1 sm:px-4 ${isOpen ? '' : 'h-0'}`.trimEnd()}
              id={`${id}-${feed}`}
              inert={!isOpen}
              key={feed}
              role="tabpanel"
              // A swiped-in feed starts under the tabs, however far down the open one is.
              {...(isOpen
                ? {}
                : { style: { transform: `translateY(var(${offsetProperty}, 0px))` } })}
            >
              {renderPane(feed, Math.abs(index - activeIndex) <= 1)}
            </div>
          )
        })}
      </div>
    </div>
  )
}

function SwipeHint({ label, onDismiss }: Readonly<{ label: string; onDismiss: () => void }>) {
  const t = useTranslate()
  return (
    <div className="flex items-center justify-center gap-1 ps-3 pt-1 text-body-sm text-fg-muted sm:ps-4">
      <span>{t('requests.feed.swipeHint', { feed: label })}</span>
      <Icon className="size-3.5" name="chevron" />
      <Button aria-label={t('action.dismiss')} onPress={onDismiss} shape="icon" variant="ghost">
        <Icon className="size-4" name="close" />
      </Button>
    </div>
  )
}

/** Which pane is in view, in panes from the first; in between two while moving. */
function positionOf(pager: HTMLElement, fallback: number): number {
  return pager.clientWidth === 0 ? fallback : Math.abs(pager.scrollLeft) / pager.clientWidth
}

/** Where a pane starts; read from right to left, a scroller counts down from nought. */
function leftOf(pager: HTMLElement, index: number): number {
  const isRtl = getComputedStyle(pager).direction === 'rtl'
  return index * pager.clientWidth * (isRtl ? -1 : 1)
}

const swipeHintStorageKey = 'solarr.feed-swipe-hint'

function isHintNew(): boolean {
  try {
    return globalThis.localStorage?.getItem(swipeHintStorageKey) !== 'seen'
  } catch {
    return true
  }
}

/** Whether to show the hint: until it was put away or acted on, once per browser. */
function useSwipeHint(): readonly [boolean, (shown: boolean) => void] {
  const [shown, setShown] = useState(isHintNew)
  return [
    shown,
    (next) => {
      setShown(next)
      if (next) return
      try {
        globalThis.localStorage?.setItem(swipeHintStorageKey, 'seen')
      } catch {
        // Nothing can be kept: it is put away for this visit.
      }
    },
  ]
}
