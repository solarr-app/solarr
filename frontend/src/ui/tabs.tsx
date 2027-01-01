import { type ReactNode, useLayoutEffect, useRef } from 'react'
import { Tab, TabList, TabPanel, Tabs as AriaTabs } from 'react-aria-components'

export type TabItem = {
  id: string
  /** What the tab shows; its text is its name. */
  label: ReactNode
}

export type TabsProps = {
  /** What the tabs choose between, for assistive technology. */
  label: string
  items: readonly TabItem[]
  selectedId: string
  onSelect: (id: string) => void
  /** Visual style: `underline` matches SectionNav for top-level page sections. */
  variant?: 'pills' | 'underline'
  /** The open tab's content. */
  children: ReactNode
}

const pillTabClass = [
  'flex min-h-control shrink-0 cursor-pointer items-center gap-2 rounded-full border px-3.5',
  'border-border-strong bg-surface-raised text-body-sm font-medium whitespace-nowrap text-fg-secondary',
  'transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
  'data-hovered:border-fg-muted data-hovered:text-fg',
  'data-selected:border-accent data-selected:bg-accent-surface data-selected:text-accent',
].join(' ')

// Matches SectionNav: underlined tabs on one full-width rule.
const underlineTabClass = [
  'flex shrink-0 cursor-pointer items-center gap-2 border-b-2 border-transparent px-3 py-2',
  'text-body-sm whitespace-nowrap text-fg-secondary outline-none',
  'transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
  'data-hovered:border-border-strong data-hovered:text-fg',
  'data-selected:border-accent data-selected:font-semibold data-selected:text-accent',
  'data-focus-visible:rounded-t-sm data-focus-visible:ring-2 data-focus-visible:ring-focus data-focus-visible:ring-inset',
].join(' ')

/**
 * Tabs over one panel, in a line that scrolls sideways where they do not fit.
 *
 * The arrows move along the tabs and Enter or Space opens one, so passing over
 * a long line of them reads nothing on the way.
 */
export function Tabs({
  children,
  items,
  label,
  onSelect,
  selectedId,
  variant = 'pills',
}: Readonly<TabsProps>) {
  const list = useRef<HTMLDivElement>(null)
  // Only this line is scrolled, never the page around it.
  useLayoutEffect(() => {
    const line = list.current
    const tab = line?.querySelector('[role="tab"][aria-selected="true"]')
    if (line === null || tab === null || tab === undefined) return
    const seen = line.getBoundingClientRect()
    const box = tab.getBoundingClientRect()
    if (box.left >= seen.left && box.right <= seen.right) return
    line.scrollLeft += (box.left + box.right - seen.left - seen.right) / 2
  }, [selectedId])

  const isUnderline = variant === 'underline'
  const tabList = (
    <TabList
      aria-label={label}
      className={
        isUnderline
          ? 'relative -mb-px flex overflow-x-auto overflow-y-hidden overscroll-x-contain [scrollbar-width:thin]'
          : 'relative -m-1 flex gap-2 overflow-x-auto overflow-y-hidden overscroll-x-contain p-1 pb-2 [scrollbar-width:thin]'
      }
      ref={list}
    >
      {items.map((item) => (
        <Tab className={isUnderline ? underlineTabClass : pillTabClass} id={item.id} key={item.id}>
          {item.label}
        </Tab>
      ))}
    </TabList>
  )
  return (
    <AriaTabs
      // The tab or control in focus has a ring of its own.
      className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-4 outline-none"
      keyboardActivation="manual"
      onSelectionChange={(id) => onSelect(String(id))}
      selectedKey={selectedId}
    >
      {isUnderline ? <div className="min-w-0 border-b border-border">{tabList}</div> : tabList}
      <TabPanel className="min-w-0 rounded-sm" id={selectedId} key={selectedId}>
        {children}
      </TabPanel>
    </AriaTabs>
  )
}
