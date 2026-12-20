import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp } from '../test/render'
import { ActivitySection, forgetActivityTabs } from './activity-nav'

/**
 * The Activity section's tabs: Downloads, History and Blocklist, each
 * its own address, switched by link and by keyboard, each returning to the
 * filters it was left with. Rendered as the route tree nests them: one layout
 * over the three pages.
 */

afterEach(() => {
  forgetActivityTabs()
})

const section = {
  layout: { component: ActivitySection, paths: ['/queue', '/history', '/blocklist'] },
}

function query(link: HTMLElement): URLSearchParams {
  return new URL(link.getAttribute('href') ?? '', 'http://solarr.invalid').searchParams
}

function tabs() {
  return screen.getByRole('navigation', { name: 'Activity sections' })
}

function tab(name: string) {
  return within(tabs()).getByRole('link', { name })
}

test('the four tabs are links, and the open one is the current page', async () => {
  const { container } = renderApp(null, { ...section, initialPath: '/history' })

  const nav = await screen.findByRole('navigation', { name: 'Activity sections' })
  const names = within(nav)
    .getAllByRole('link')
    .map((link) => link.textContent)
  expect(names).toEqual(['Downloads', 'History', 'Blocklist', 'Unused downloads'])
  expect(tab('History')).toHaveAttribute('aria-current', 'page')
  expect(tab('Downloads')).not.toHaveAttribute('aria-current')
  await expectNoAccessibilityViolations(container)
})

test('a tab chosen by keyboard keeps focus once its page opens', async () => {
  // The tab row is the section's, not each page's: switching swaps only the
  // page below it, so focus stays on the tab rather than falling to the body.
  const user = userEvent.setup()
  renderApp(null, { ...section, initialPath: '/queue' })

  await screen.findByRole('navigation', { name: 'Activity sections' })
  await user.tab()
  await user.tab()
  expect(tab('History')).toHaveFocus()
  await user.keyboard('{Enter}')
  await waitFor(() => expect(tab('History')).toHaveAttribute('aria-current', 'page'))
  expect(tab('History')).toHaveFocus()
})

test('switching tabs keeps each tab’s filters, but not its page', async () => {
  const user = userEvent.setup()
  renderApp(null, { ...section, initialPath: '/queue?state=failed&page=2' })

  await screen.findByRole('navigation', { name: 'Activity sections' })
  await user.click(tab('History'))
  await waitFor(() => expect(tab('History')).toHaveAttribute('aria-current', 'page'))

  // Downloads is offered back with its filter; the page may have moved since,
  // so it reopens at the start. History, never filtered, opens on its default.
  const back = tab('Downloads')
  expect(query(back).get('state')).toBe('failed')
  expect(query(back).get('page')).toBeNull()
  expect(query(tab('Blocklist')).toString()).toBe('')

  await user.click(back)
  await waitFor(() => expect(tab('Downloads')).toHaveAttribute('aria-current', 'page'))
  expect(query(tab('History')).toString()).toBe('')
})

test('a trailing slash is still the tab it names, as the router reads it', async () => {
  const user = userEvent.setup()
  renderApp(null, { ...section, initialPath: '/history/?state=imported' })

  await screen.findByRole('navigation', { name: 'Activity sections' })
  await user.click(tab('Blocklist'))
  await waitFor(() => expect(tab('Blocklist')).toHaveAttribute('aria-current', 'page'))
  expect(query(tab('History')).get('state')).toBe('imported')
})
