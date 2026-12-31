import { type ReactNode, useCallback, useEffect, useRef, useState } from 'react'

import { useTranslate } from '../../i18n/i18n-context'
import { Button, Icon, Panel } from '../../ui'

export type HorizontalStripPanelProps = {
  /** Extra controls placed before the step buttons in the panel header. */
  actions?: ReactNode
  children: ReactNode
  id?: string | undefined
  /** Optional line rendered directly above the strip inside the panel. */
  preamble?: ReactNode
  title: string
}

/**
 * A flat panel holding a single horizontal scroll shelf with header step buttons
 * on overflow. Bleeds edge-to-edge on phones without widening the document.
 */
export function HorizontalStripPanel({
  actions,
  children,
  id,
  preamble,
  title,
}: Readonly<HorizontalStripPanelProps>) {
  const t = useTranslate()
  const scroller = useRef<HTMLDivElement>(null)
  const [edges, setEdges] = useState({ atEnd: true, atStart: true, overflows: false })

  const measure = useCallback(() => {
    const element = scroller.current
    if (element === null) return
    const overflows = element.scrollWidth > element.clientWidth + 1
    setEdges({
      atEnd: !overflows || element.scrollLeft + element.clientWidth >= element.scrollWidth - 2,
      atStart: !overflows || element.scrollLeft <= 2,
      overflows,
    })
  }, [])

  useEffect(() => {
    const element = scroller.current
    if (element === null) return
    measure()
    const observer =
      typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => measure())
    observer?.observe(element)
    return () => observer?.disconnect()
  }, [children, measure])

  const step = (direction: -1 | 1) => {
    const element = scroller.current
    if (element === null) return
    const reduced =
      typeof globalThis.matchMedia === 'function' &&
      globalThis.matchMedia('(prefers-reduced-motion: reduce)').matches
    const distance = Math.max(240, Math.round(element.clientWidth * 0.8))
    const behavior: ScrollBehavior = reduced ? 'auto' : 'smooth'
    if (typeof element.scrollBy === 'function') {
      element.scrollBy({ behavior, left: direction * distance })
    } else {
      element.scrollLeft += direction * distance
    }
  }

  const headerActions =
    actions === undefined && !edges.overflows ? undefined : (
      <div className="flex flex-wrap items-center gap-2">
        {actions}
        {edges.overflows ? (
          <div className="hidden items-center gap-1 sm:flex">
            <Button
              aria-label={t('requests.strip.previous', { section: title })}
              isDisabled={edges.atStart}
              onPress={() => step(-1)}
              shape="icon"
            >
              <Icon className="size-4 rotate-180 rtl:rotate-0" name="chevron" />
            </Button>
            <Button
              aria-label={t('requests.strip.next', { section: title })}
              isDisabled={edges.atEnd}
              onPress={() => step(1)}
              shape="icon"
            >
              <Icon className="size-4 rtl:rotate-180" name="chevron" />
            </Button>
          </div>
        ) : null}
      </div>
    )

  return (
    <div className="min-w-0 scroll-mt-20" id={id}>
      <Panel actions={headerActions} isFlat title={title}>
        {preamble}
        {/* Positioned, so absolutely placed descendants (such as sr-only labels) clip here. */}
        <div
          className="relative flex min-w-0 snap-x snap-proximity gap-3 overflow-x-auto scroll-smooth pb-2 max-md:-mx-panel max-md:scroll-px-panel max-md:px-panel motion-reduce:scroll-auto"
          data-strip-scroller=""
          onScroll={measure}
          ref={scroller}
        >
          {children}
        </div>
      </Panel>
    </div>
  )
}
