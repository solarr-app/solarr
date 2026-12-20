import type { ReactNode } from 'react'

export type FactLineProps = {
  children: ReactNode
  className?: string
}

/**
 * Short facts about one row, read as `A · B · C`.
 *
 * Each fact carries its separator in front of it, inside a gutter the outer
 * box clips: a fact that wraps to the start of a line loses its dot, so no
 * line ever ends or begins with a dangling "·". The dot has empty alt text.
 */
export function FactLine({ children, className }: FactLineProps) {
  return (
    <div
      className={['overflow-hidden text-body-sm text-fg-secondary', className ?? '']
        .join(' ')
        .trimEnd()}
    >
      <div className="-ms-4 flex flex-wrap gap-y-0.5" data-row-facts="">
        {children}
      </div>
    </div>
  )
}

export type FactProps = {
  children: ReactNode
  className?: string
}

export function Fact({ children, className }: FactProps) {
  return (
    <span
      className={[
        "relative min-w-0 max-w-full ps-4 before:absolute before:start-1.5 before:font-sans before:content-['·'_/_'']",
        className ?? '',
      ]
        .join(' ')
        .trimEnd()}
    >
      {children}
    </span>
  )
}
