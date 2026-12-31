import { useId, type ReactNode } from 'react'

import type { StatusTone } from './status'

export type PanelProps = {
  title: ReactNode
  /** Keep the region heading for navigation without repeating the page title visually. */
  titleHidden?: boolean
  /** 1 where the panel opens the page and its title is the page's name (a title page). */
  headingLevel?: 1 | 2
  description?: ReactNode
  actions?: ReactNode
  tone?: StatusTone
  /** Framed only where there is room for it: on a phone a line above sets it apart. */
  isFlat?: boolean
  children?: ReactNode
  className?: string
}

/**
 * The single container element. Every panel is a labelled region, so keyboard
 * and screen-reader users can move between the operational blocks on a page
 * instead of reading them in order.
 */
export function Panel({
  actions,
  children,
  className,
  description,
  headingLevel = 2,
  isFlat = false,
  title,
  titleHidden = false,
  tone,
}: PanelProps) {
  const headingId = useId()
  const Heading = headingLevel === 1 ? 'h1' : 'h2'
  const isHeaderShown = !titleHidden || Boolean(description) || Boolean(actions)
  return (
    <section
      aria-labelledby={headingId}
      className={[
        // `min-w-0`: a panel is a grid item, and a grid item is as wide as
        // its widest content unless told otherwise — a wide table inside one
        // would push the whole page sideways instead of scrolling in place.
        'min-w-0 rounded-lg border border-border/75 bg-surface-raised/85 p-panel shadow-raised',
        isFlat
          ? 'max-md:rounded-none max-md:border-x-0 max-md:border-b-0 max-md:bg-none max-md:bg-transparent max-md:px-0 max-md:pt-4 max-md:pb-0 max-md:shadow-none max-md:first:border-t-0 max-md:first:pt-0'
          : '',
        className ?? '',
      ]
        .join(' ')
        .trimEnd()}
      data-tone={tone}
    >
      {/* The actions sit on the title's line and, being taller than it, reach
          past it rather than pushing it down. */}
      <div className="flex min-w-0 flex-wrap items-baseline justify-between gap-x-3 gap-y-3 sm:gap-y-4.5">
        <div className="grid min-w-0 gap-1">
          <Heading
            className={
              titleHidden
                ? 'sr-only'
                : headingLevel === 1
                  ? 'min-w-0 break-words text-heading text-fg'
                  : 'min-w-0 break-words text-title text-fg'
            }
            id={headingId}
          >
            {title}
          </Heading>
          {description ? (
            <p className="max-w-prose text-body-sm text-pretty text-fg-muted">{description}</p>
          ) : null}
        </div>
        {actions ? (
          <div className="flex w-full min-w-0 flex-wrap items-center gap-2 sm:-my-1.5 sm:w-auto">
            {actions}
          </div>
        ) : null}
      </div>
      {children ? (
        <div className={['grid min-w-0 gap-4', isHeaderShown ? 'mt-4' : ''].join(' ').trimEnd()}>
          {children}
        </div>
      ) : null}
    </section>
  )
}
