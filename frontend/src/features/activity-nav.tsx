import { Outlet, useLocation } from '@tanstack/react-router'
import { useEffect } from 'react'

import { useTranslate } from '../i18n/i18n-context'
import { QueueNoticesProvider } from './queue-notices'
import { SectionNav } from './section-nav'

const tabs = ['/queue', '/history', '/blocklist', '/unused-downloads'] as const

type ActivityTab = (typeof tabs)[number]

type Search = Readonly<Record<string, unknown>>

/**
 * How each tab's question was last left, for the life of the page.
 *
 * Switching from a filtered History to Downloads and back returns to the same
 * filter, as Sonarr's Activity tabs keep theirs. The page number is not kept:
 * the list may have moved since, and a remembered page could now be past its
 * end. Kept in memory rather than in storage, so a reload starts from each
 * tab's default, which is what the reloaded page's URL already states.
 */
const leftAt = new Map<ActivityTab, Search>()

/** Forget every tab's filters: on sign-out, so the next person starts clean. */
export function forgetActivityTabs(): void {
  leftAt.clear()
}

/**
 * The tab an address is. The router already drops a trailing slash
 * (`/history/` reads as `/history`), which the tab test holds it to.
 */
function tabOf(pathname: string): ActivityTab | undefined {
  return tabs.find((tab) => tab === pathname)
}

function withoutPage(search: Search): Search {
  const { page: _page, ...question } = search
  return question
}

/**
 * Downloads, History and Blocklist as tabs of one Activity section.
 *
 * Links styled as tabs rather than a tab widget: each tab is its own address
 * with its own filters in the URL, so a tab can be bookmarked, opened in a new
 * browser tab and reached with Back, and the current one is announced with
 * `aria-current`. The pages keep their addresses (`/queue`, `/history`,
 * `/blocklist`), so links and bookmarks from before the grouping still open.
 */
export function ActivityNav() {
  const t = useTranslate()
  const pathname = useLocation({ select: (location) => location.pathname })
  const search = useLocation({ select: (location) => location.search as Search })
  const here = tabOf(pathname)

  useEffect(() => {
    if (here !== undefined) leftAt.set(here, withoutPage(search))
  }, [here, search])

  const remembered = (tab: ActivityTab): Search | undefined =>
    tab === here ? search : leftAt.get(tab)
  return (
    <SectionNav
      items={[
        { label: t('nav.queue'), search: remembered('/queue'), to: '/queue' },
        { label: t('nav.history'), search: remembered('/history'), to: '/history' },
        { label: t('nav.blocklist'), search: remembered('/blocklist'), to: '/blocklist' },
        {
          label: t('nav.unusedDownloads'),
          search: remembered('/unused-downloads'),
          to: '/unused-downloads',
        },
      ]}
      label={t('activity.sectionNavigation')}
    />
  )
}

/**
 * The Activity section: its tabs above whichever tab is open.
 *
 * One layout over the three pages, so switching tabs swaps only the page
 * below: the tab row stays mounted and keeps focus on the tab a keyboard
 * reader just chose, and what Downloads' row writes did outlives a visit to
 * another tab.
 */
export function ActivitySection() {
  return (
    <QueueNoticesProvider>
      <div className="grid gap-4">
        <ActivityNav />
        <Outlet />
      </div>
    </QueueNoticesProvider>
  )
}
