import {
  type KeyboardEvent,
  type ReactNode,
  useDeferredValue,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from 'react'

import { useTranslate } from '../../i18n/i18n-context'
import { Button, Icon, useReducedMotion } from '../../ui'
import { belowBarsClass } from './phone-filter-bar'

export type SwipePagerProps<T extends string> = {
  /** What the tabs choose between, for assistive technology. */
  label: string
  options: readonly Readonly<{ label: string; value: T }>[]
  value: T
  onChange: (value: T) => void
  /** One pane's content, asked for the open pane and what a swipe reaches next. */
  renderPane: (value: T) => ReactNode
}

/** Without `scrollend`, how long a scroll must rest before it counts as settled. */
const SETTLE_MS = 150

/**
 * Lists side by side, turned by swiping or by their tabs. The browser's own
 * scroll snapping moves the panes; this follows it with the tab underline and
 * reports the pane it comes to rest on.
 *
 * The page scrolls, not the panes, so each pane keeps the shell's behaviour. A
 * pane that is not open takes no height and is inert.
 */
export function SwipePager<T extends string>({
  label: groupLabel,
  onChange,
  options,
  renderPane,
  value,
}: Readonly<SwipePagerProps<T>>) {
  const id = useId()
  const reducedMotion = useReducedMotion()
  const tabs = useRef<HTMLDivElement>(null)
  const indicator = useRef<HTMLSpanElement>(null)
  const panes = useRef<HTMLDivElement>(null)
  // The pane a tab press is on its way to: rests before it are not choices.
  const heading = useRef<number | null>(null)
  const settling = useRef<ReturnType<typeof setTimeout>>(undefined)
  const [hint, setHint] = useSwipeHint()
  const activeIndex = options.findIndex((option) => option.value === value)
  const next = options[activeIndex + 1]
  // What is beside the open pane is drawn once the swipe has landed, not as it lands.
  const drawnIndex = useDeferredValue(activeIndex)
  // The other panes stand level with what the reader sees of the open one.
  const isLevel = useRef(false)

  const tabAt = (index: number) =>
    tabs.current?.querySelectorAll<HTMLElement>('[role="tab"]')[index]

  const follow = () => {
    const pager = panes.current
    if (pager === null || indicator.current === null) return
    const position = positionOf(pager, activeIndex)
    const from = tabAt(Math.floor(position))
    const to = tabAt(Math.ceil(position)) ?? from
    if (from === undefined || to === undefined) return
    const bar = tabs.current
    // Read before anything is written, or every frame would lay the page out twice.
    const room = bar !== null && bar.scrollWidth > bar.clientWidth ? bar.clientWidth : null
    const part = position - Math.floor(position)
    const between = (a: number, b: number) => a + (b - a) * part
    const left = between(from.offsetLeft, to.offsetLeft)
    const width = between(from.offsetWidth, to.offsetWidth)
    indicator.current.style.transform = `translateX(${left}px)`
    indicator.current.style.width = `${width}px`
    // Every tab is set: React may have marked one while another was under way.
    const nearest = Math.round(position)
    for (const [index, tab] of [
      ...(tabs.current?.querySelectorAll('[role="tab"]') ?? []),
    ].entries()) {
      tab.toggleAttribute('data-current', index === nearest)
    }
    // Where the tabs do not all fit, the one under way stays in view.
    if (bar !== null && room !== null) bar.scrollLeft = left + width / 2 - room / 2
  }

  /** How far the open pane has been scrolled under the tabs. */
  const depth = () => {
    const pager = panes.current
    const bar = tabs.current
    if (pager === null || bar === null) return 0
    return Math.max(0, bar.getBoundingClientRect().bottom - pager.getBoundingClientRect().top)
  }

  /** Written on the panes themselves: an inherited property would restyle every card. */
  const level = (offset: number | null) => {
    isLevel.current = offset !== null
    for (const [index, pane] of [...(panes.current?.children ?? [])].entries()) {
      if (!(pane instanceof HTMLElement)) continue
      const isMoved = offset !== null && offset > 0 && index !== activeIndex
      pane.style.transform = isMoved ? `translateY(${offset}px)` : ''
    }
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
    const rested = options[index]
    if (rested === undefined || index === activeIndex) {
      level(null)
      return
    }
    setHint(false)
    onChange(rested.value)
  }

  const release = () => {
    heading.current = null
  }

  const onScroll = () => {
    const pager = panes.current
    if (pager === null) return
    if (heading.current === null && !isLevel.current) level(depth())
    follow()
    if (!('onscrollend' in globalThis)) {
      clearTimeout(settling.current)
      settling.current = setTimeout(settle, SETTLE_MS)
    }
  }

  // Before paint, so a pane opened by its address is not seen sliding in, and a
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
    // The pane now open starts at its top, where a swipe already drew it.
    const under = depth()
    if (under > 0) globalThis.scrollBy({ behavior: 'instant', top: -under })
    level(null)
    if (pager.clientWidth === 0) return
    // Already there, unless a scroll to another pane has only just set off.
    const isThere = Math.abs(positionOf(pager, activeIndex) - activeIndex) < 0.01
    if (isThere && heading.current === null) return
    heading.current = activeIndex
    pager.scrollTo({
      behavior: reducedMotion ? 'instant' : 'smooth',
      left: leftOf(pager, activeIndex),
    })
  }, [activeIndex, reducedMotion])

  const choose = (index: number) => {
    const chosen = options[(index + options.length) % options.length]
    if (chosen === undefined) return
    tabAt(options.indexOf(chosen))?.focus({ preventScroll: true })
    if (chosen.value !== value) onChange(chosen.value)
  }

  const onKeyDown = (event: KeyboardEvent) => {
    const to = {
      ArrowLeft: activeIndex - 1,
      ArrowRight: activeIndex + 1,
      End: options.length - 1,
      Home: 0,
    }[event.key]
    if (to === undefined) return
    event.preventDefault()
    choose(to)
  }

  return (
    <div className="-mx-3 sm:-mx-4">
      <div className="sticky top-[calc(var(--shell-bar-h,3.5rem)+var(--page-bar-h,0px))] z-10 bg-surface px-3 py-1.5 sm:px-4">
        <div
          aria-label={groupLabel}
          className="relative flex items-center gap-1.5 overflow-x-auto py-0.5 [scrollbar-width:none]"
          onKeyDown={onKeyDown}
          ref={tabs}
          role="tablist"
        >
          <span
            aria-hidden="true"
            className="pointer-events-none absolute inset-y-0.5 left-0 rounded-full border border-accent bg-accent-surface"
            data-testid="pager-indicator"
            ref={indicator}
          />
          {options.map(({ label, value: option }, index) => (
            <button
              aria-controls={`${id}-${option}`}
              aria-selected={index === activeIndex}
              className={[
                'relative z-10 min-h-9 shrink-0 cursor-pointer rounded-full border px-3 text-body-sm font-medium whitespace-nowrap -outline-offset-2',
                'transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
                'border-border-strong text-fg-secondary not-data-current:hover:border-fg-muted not-data-current:hover:text-fg',
                // The tab under the indicator, also while a swipe is under way.
                'data-current:border-transparent data-current:text-accent',
              ].join(' ')}
              data-current={index === activeIndex ? '' : undefined}
              id={`${id}-${option}-tab`}
              key={option}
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
        className="relative flex min-h-[calc(100dvh-7rem-var(--page-bar-h,0px))] snap-x snap-mandatory items-start overflow-x-auto overflow-y-hidden overscroll-x-contain [scrollbar-width:none]"
        data-testid="swipe-pager"
        // A reader who takes over decides where it rests.
        onPointerDown={release}
        onWheel={release}
        onScroll={onScroll}
        onScrollEnd={settle}
        ref={panes}
      >
        {options.map(({ value: option }, index) => {
          const isOpen = index === activeIndex
          return (
            <div
              aria-labelledby={`${id}-${option}-tab`}
              className={`${belowBarsClass} w-full shrink-0 snap-start snap-always px-3 pt-4 pb-1 sm:px-4 ${isOpen ? '' : 'h-0'}`.trimEnd()}
              id={`${id}-${option}`}
              inert={!isOpen}
              key={option}
              role="tabpanel"
            >
              {isOpen || Math.abs(index - drawnIndex) <= 1 ? renderPane(option) : null}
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
