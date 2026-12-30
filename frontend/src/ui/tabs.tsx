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
  /** The open tab's content. */
  children: ReactNode
}

const tabClass = [
  'flex min-h-control shrink-0 cursor-pointer items-center gap-2 rounded-full border px-3.5',
  'border-border-strong bg-surface-raised text-body-sm font-medium whitespace-nowrap text-fg-secondary',
  'transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
  'data-hovered:border-fg-muted data-hovered:text-fg',
  'data-selected:border-accent data-selected:bg-accent-surface data-selected:text-accent',
].join(' ')

/**
 * Tabs over one panel, in a line that scrolls sideways where they do not fit.
 *
 * The arrows move along the tabs and Enter or Space opens one, so passing over
 * a long line of them reads nothing on the way.
 */
export function Tabs({ children, items, label, onSelect, selectedId }: Readonly<TabsProps>) {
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

  return (
    <AriaTabs
      // The tab or control in focus has a ring of its own.
      className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-4 outline-none"
      keyboardActivation="manual"
      onSelectionChange={(id) => onSelect(String(id))}
      selectedKey={selectedId}
    >
      <TabList
        aria-label={label}
        // Room for the focus ring, which the scrolling edge would cut. Positioned, so
        // that a tab's words for screen readers scroll with it instead of widening the page.
        className="relative -m-1 flex gap-2 overflow-x-auto overscroll-x-contain p-1 pb-2 [scrollbar-width:thin]"
        ref={list}
      >
        {items.map((item) => (
          <Tab className={tabClass} id={item.id} key={item.id}>
            {item.label}
          </Tab>
        ))}
      </TabList>
      <TabPanel className="min-w-0 rounded-sm" id={selectedId} key={selectedId}>
        {children}
      </TabPanel>
    </AriaTabs>
  )
}
