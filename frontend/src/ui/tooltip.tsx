import type { DOMAttributes, ReactElement, ReactNode } from 'react'
import {
  Focusable,
  Tooltip as AriaTooltip,
  TooltipTrigger,
  type TooltipProps as AriaTooltipProps,
} from 'react-aria-components'

export type TooltipProps = {
  /** Visible on hover and keyboard focus; it must repeat the trigger's name. */
  label?: string
  /** Rich hover preview surface (e.g. a poster + summary card). */
  content?: ReactNode
  /**
   * A React Aria button, or any element that forwards its ref and DOM props,
   * such as a router link. Links are wrapped so they can own the trigger.
   */
  children: ReactElement
  /** A plain element needs wrapping; a React Aria button is a trigger already. */
  trigger?: 'button' | 'element' | undefined
  placement?: AriaTooltipProps['placement']
  isDisabled?: boolean | undefined
}

const tooltipClass = [
  'rounded-sm bg-fg px-2 py-1 text-body-sm text-surface shadow-overlay',
  'transition-opacity ease-standard duration-[var(--solarr-duration-fast)]',
  'data-entering:opacity-0 data-exiting:opacity-0',
].join(' ')

const richTooltipClass = [
  'rounded-md border border-border-strong bg-surface-overlay p-2.5 text-body-sm text-fg shadow-overlay',
  'transition-opacity ease-standard duration-[var(--solarr-duration-fast)]',
  'data-entering:opacity-0 data-exiting:opacity-0',
].join(' ')

/**
 * A short label for a control that shows only an icon. Never the only name:
 * the trigger carries the same text as its accessible name, so a touch reader
 * who never hovers loses nothing.
 */
export function Tooltip({
  children,
  content,
  isDisabled,
  label,
  placement = 'end',
  trigger = 'button',
}: TooltipProps) {
  // Focusable's type admits only host elements, but it needs no more than a
  // forwarded ref and spread DOM props, which a router link provides.
  const element = children as ReactElement<DOMAttributes<Element>, string>
  const body = content ?? label
  return (
    <TooltipTrigger closeDelay={0} delay={300} isDisabled={isDisabled ?? false}>
      {trigger === 'element' ? <Focusable>{element}</Focusable> : children}
      <AriaTooltip
        className={content !== undefined ? richTooltipClass : tooltipClass}
        offset={8}
        placement={placement}
      >
        {body}
      </AriaTooltip>
    </TooltipTrigger>
  )
}
