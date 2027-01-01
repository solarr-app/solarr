import { Link, useLocation, type LinkProps } from '@tanstack/react-router'
import { useLayoutEffect, useRef } from 'react'

export type SectionNavItem = {
  to: NonNullable<LinkProps['to']>
  label: string
  /** Active only on this exact address, as an index is, rather than below it. */
  exact?: boolean
  /** The address's own query, where a sibling remembers how it was left. */
  search?: Readonly<Record<string, unknown>> | undefined
}

// Underlined tabs on one rule: the current page sits on the line, the
// others above it, as Activity's tabs read.
const itemBase = [
  '-mb-px flex border-b-2 px-3 py-2 text-body-sm whitespace-nowrap',
  'transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
].join(' ')

/**
 * The sibling pages of one area, from inside any of them.
 *
 * Settings, System and Activity share it, so moving between the pages of an
 * area reads and behaves the same wherever it is. One line that scrolls
 * sideways on a narrow screen rather than wrapping, since a second row of
 * tabs would leave the first row's rule mid-air. It opens scrolled to the
 * current page, which otherwise can be the one tab out of sight.
 */
export function SectionNav({
  items,
  label,
}: Readonly<{ items: readonly SectionNavItem[]; label: string }>) {
  const nav = useRef<HTMLElement>(null)
  const pathname = useLocation({ select: (location) => location.pathname })
  useLayoutEffect(() => {
    const strip = nav.current
    const current = strip?.querySelector('[aria-current="page"]')
    if (!strip || !current) return
    const frame = strip.getBoundingClientRect()
    const tab = current.getBoundingClientRect()
    // Only its own sideways scroll: `scrollIntoView` would move the page too.
    if (tab.left < frame.left || tab.right > frame.right)
      strip.scrollLeft += (tab.left + tab.right - frame.left - frame.right) / 2
  }, [pathname])
  return (
    <nav aria-label={label} className="min-w-0 overflow-x-auto overflow-y-hidden" ref={nav}>
      <ul className="flex min-w-max list-none border-b border-border p-0">
        {items.map((item) => (
          <li key={item.to}>
            <SectionNavLink item={item} />
          </li>
        ))}
      </ul>
    </nav>
  )
}

/** One sibling, marked current by the router. */
function SectionNavLink({ item }: Readonly<{ item: SectionNavItem }>) {
  return (
    <Link
      activeOptions={{ exact: item.exact ?? false }}
      activeProps={{
        className: `${itemBase} border-accent font-semibold text-accent`,
      }}
      inactiveProps={{
        className: `${itemBase} border-transparent text-fg-secondary hover:border-border-strong hover:text-fg`,
      }}
      {...(item.search === undefined ? {} : { search: item.search })}
      to={item.to}
    >
      {item.label}
    </Link>
  )
}
