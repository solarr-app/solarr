import { useState, type ReactNode } from 'react'
import {
  Button as AriaButton,
  Disclosure as AriaDisclosure,
  DisclosurePanel as AriaDisclosurePanel,
  Heading,
} from 'react-aria-components'

import { Icon } from './icon'
import type { StatusTone } from './status'

export type DisclosureProps = {
  /** The section's visible heading. It is also the toggle's accessible name. */
  label: string
  /** Read after the label on the same toggle: what the section contains. */
  hint?: string
  /** Optional decorative summary element (e.g. a compact progress bar) beside the label. */
  indicator?: ReactNode
  /**
   * Controls that belong to the section rather than to its toggle. They are
   * rendered beside the toggle and never inside it, because a control nested
   * in a button is reachable by neither of them.
   */
  actions?: ReactNode
  /** What is happening to the section now; shown under its header even while it is folded. */
  status?: ReactNode
  tone?: StatusTone
  /**
   * Part of a `Panel`: a line across it sets the section apart, not a box of its own.
   * Its header fills what lies between two of those lines, edge to edge.
   */
  isFlat?: boolean
  /** Whether the section starts open. A section that needs a person should. */
  defaultExpanded?: boolean
  /**
   * Held by the caller instead, for a section that opens because of something
   * done outside it: a control that moves into a closed section has to open it
   * for keyboard focus to follow. `defaultExpanded` is then ignored.
   */
  isExpanded?: boolean
  onExpandedChange?: (expanded: boolean) => void
  children: ReactNode
  className?: string
  'data-row-key'?: string
  'data-testid'?: string
}

const triggerClass = [
  'flex min-h-control w-full min-w-0 cursor-pointer items-baseline gap-2 rounded-sm py-1.5',
  'text-start transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
  'data-disabled:cursor-not-allowed data-disabled:opacity-55',
].join(' ')

/**
 * One collapsible section of a longer list.
 *
 * React Aria owns the button-to-panel association, the expanded state it
 * announces and the keyboard path to it, so a section can be opened without a
 * pointer and a screen reader is told whether the content below is there. The
 * heading is a real heading, which is what lets a reader jump between sections
 * of a three-hundred-item page instead of walking it.
 *
 * The toggle is the whole header line rather than a separate chevron: a target
 * with twenty sections would otherwise put twenty small hit areas on a page.
 */
export function Disclosure({
  actions,
  children,
  className,
  'data-row-key': rowKey,
  'data-testid': testId,
  defaultExpanded = false,
  hint,
  indicator,
  isExpanded,
  isFlat = false,
  label,
  onExpandedChange,
  status,
  tone,
}: DisclosureProps) {
  // Expansion is held rather than left to React Aria alone so the panel's
  // content can be absent while it is closed. A collapsed section that still
  // renders its rows costs a three-hundred-item target three hundred rows of
  // DOM, and every checkbox in them is a tab stop the layout hides.
  const [held, setExpanded] = useState(defaultExpanded)
  const expanded = isExpanded ?? held
  return (
    <AriaDisclosure
      className={[
        'group min-w-0',
        isFlat
          ? '-mx-panel border-t border-border/65'
          : 'rounded-md border border-border/65 bg-surface-sunken/35 px-2.5 py-2',
        className ?? '',
      ]
        .join(' ')
        .trimEnd()}
      data-row-key={rowKey}
      data-tone={tone}
      data-testid={testId}
      isExpanded={expanded}
      onExpandedChange={(next) => {
        setExpanded(next)
        onExpandedChange?.(next)
      }}
    >
      <div
        className={[
          'flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1',
          isFlat
            ? 'px-panel py-2.5 transition-colors ease-standard duration-[var(--solarr-duration-fast)] has-[h3_[data-hovered]]:bg-surface-sunken'
            : 'sm:gap-y-3',
        ].join(' ')}
      >
        {/* A real basis, not flex-1: with a zero basis the heading squeezes
            to one word per line before the actions ever wrap below it. */}
        <Heading className="min-w-0 grow basis-40" level={3}>
          <AriaButton
            className={`${triggerClass} ${isFlat ? '' : 'px-2.5 data-hovered:bg-surface-sunken'}`.trimEnd()}
            slot="trigger"
          >
            <Icon
              className={[
                'size-4 shrink-0 self-center text-fg-muted transition-transform ease-standard duration-[var(--solarr-duration-fast)]',
                expanded ? 'rotate-90 rtl:-rotate-90' : 'rtl:-rotate-180',
              ].join(' ')}
              name="chevron"
            />
            {/* What does not fit beside the label goes under it, not under the chevron. */}
            <span className="flex min-w-0 flex-wrap items-baseline gap-x-2">
              <span className="text-title text-fg">{label}</span>
              {indicator === undefined ? null : (
                <span aria-hidden="true" className="inline-flex items-center self-center">
                  {indicator}
                </span>
              )}
              {/* The separator is a text node, not a CSS gap: the toggle's
                accessible name is the two spans concatenated, and a gap the
                name computation cannot see runs them into one word. */}
              {hint === undefined ? null : (
                <>
                  {' '}
                  <span className="text-body-sm text-fg-muted">{hint}</span>
                </>
              )}
            </span>
          </AriaButton>
        </Heading>
        {actions === undefined ? null : (
          <div className="flex flex-wrap items-baseline gap-3">{actions}</div>
        )}
      </div>
      <div className={isFlat ? 'px-panel' : 'contents'}>{status}</div>
      <AriaDisclosurePanel
        className={[
          'grid min-w-0 gap-3',
          isFlat ? 'px-panel' : '',
          expanded ? (isFlat ? 'pt-1 pb-4' : 'mt-2') : '',
        ]
          .join(' ')
          .trimEnd()}
      >
        {expanded ? children : null}
      </AriaDisclosurePanel>
    </AriaDisclosure>
  )
}
