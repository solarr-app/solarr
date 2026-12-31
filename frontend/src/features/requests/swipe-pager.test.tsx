import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, beforeEach, expect, test, vi } from 'vite-plus/test'

import type { DiscoveryFeed } from '../../api/reads'
import { reducedMotionQuery } from '../../design/appearance'
import { discoveryFeeds } from '../../routing/state'
import { expectNoAccessibilityViolations } from '../../test/axe'
import { setMedia } from '../../test/media'
import { renderApp } from '../../test/render'
import { SwipePager } from './swipe-pager'

const WIDTH = 360
const labels: Readonly<Record<DiscoveryFeed, string>> = {
  popular: 'Popular',
  top_rated: 'Top rated',
  trending: 'Trending',
  upcoming: 'Coming soon',
}

const changed = vi.fn()

function Feeds() {
  const [active, setActive] = useState<DiscoveryFeed>('trending')
  return (
    <SwipePager
      label="Feed"
      onChange={(feed) => {
        changed(feed)
        setActive(feed)
      }}
      options={discoveryFeeds.map((feed) => ({ label: labels[feed], value: feed }))}
      renderPane={(feed) => <button type="button">{feed}</button>}
      value={active}
    />
  )
}

const scrolls = vi.fn()

beforeEach(() => {
  changed.mockReset()
  scrolls.mockReset()
  // jsdom lays nothing out: every box is one phone wide, and a scroll lands at once.
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(WIDTH)
  Object.defineProperty(Element.prototype, 'scrollTo', {
    configurable: true,
    value(this: Element, options: ScrollToOptions) {
      scrolls(options)
      this.scrollLeft = options.left ?? 0
    },
  })
})

afterEach(() => {
  vi.restoreAllMocks()
  Reflect.deleteProperty(Element.prototype, 'scrollTo')
})

const pager = () => screen.getByTestId('swipe-pager')
const tab = (name: string) => screen.getByRole('tab', { name })

function drag(ratio: number) {
  pager().scrollLeft = ratio * WIDTH
  fireEvent.scroll(pager())
}

function settle() {
  act(() => {
    pager().dispatchEvent(new Event('scrollend'))
  })
}

test('one pane is open to the keyboard and to assistive technology, named by its tab', async () => {
  renderApp(<Feeds />)

  expect(await screen.findByRole('tab', { name: 'Trending' })).toHaveAttribute(
    'aria-selected',
    'true',
  )
  const [open, ...closed] = [...pager().children]
  expect(open).toHaveAttribute('role', 'tabpanel')
  expect(open).toHaveAttribute('aria-labelledby', tab('Trending').id)
  expect(open).not.toHaveAttribute('inert')
  expect(closed).toHaveLength(3)
  for (const pane of closed) expect(pane).toHaveAttribute('inert')
  // Only the open pane and those beside it are asked to load.
  expect(open).toHaveTextContent('trending')
  expect(closed.map((pane) => pane.textContent)).toEqual(['popular', '', ''])
  await expectNoAccessibilityViolations(document.body)
})

test('a tab opens its pane, and the arrow keys, Home and End move between tabs', async () => {
  const user = userEvent.setup()
  renderApp(<Feeds />)

  await user.click(await screen.findByRole('tab', { name: 'Coming soon' }))
  expect(changed).toHaveBeenLastCalledWith('upcoming')
  expect(scrolls).toHaveBeenLastCalledWith({ behavior: 'smooth', left: 2 * WIDTH })

  await user.keyboard('{ArrowRight}')
  expect(changed).toHaveBeenLastCalledWith('top_rated')
  expect(tab('Top rated')).toHaveFocus()
  await user.keyboard('{ArrowRight}')
  expect(tab('Trending')).toHaveFocus()
  await user.keyboard('{End}')
  expect(tab('Top rated')).toHaveFocus()
  await user.keyboard('{Home}')
  expect(tab('Trending')).toHaveFocus()
  expect(tab('Popular')).toHaveAttribute('tabindex', '-1')
})

test('a swipe changes the feed once, when it settles, and is not scrolled again', async () => {
  renderApp(<Feeds />)
  await screen.findByRole('tab', { name: 'Trending' })

  drag(0.4)
  drag(0.8)
  drag(1)
  expect(changed).not.toHaveBeenCalled()
  settle()

  expect(changed).toHaveBeenCalledExactlyOnceWith('popular')
  expect(tab('Popular')).toHaveAttribute('aria-selected', 'true')
  expect(scrolls).not.toHaveBeenCalled()
  settle()
  expect(changed).toHaveBeenCalledOnce()
})

test('a swipe that falls back changes nothing', async () => {
  renderApp(<Feeds />)
  await screen.findByRole('tab', { name: 'Trending' })
  drag(0.3)
  drag(0)
  settle()
  expect(changed).not.toHaveBeenCalled()
})

test('the indicator follows the swipe between two tabs', async () => {
  vi.spyOn(HTMLElement.prototype, 'offsetLeft', 'get').mockImplementation(function offset(
    this: HTMLElement,
  ) {
    return discoveryFeeds.findIndex((feed) => labels[feed] === this.textContent) * 90
  })
  vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(90)
  renderApp(<Feeds />)
  await screen.findByRole('tab', { name: 'Trending' })
  const indicator = screen.getByTestId('pager-indicator')
  expect(indicator.style.transform).toBe('translateX(0px)')

  drag(0.5)
  expect(indicator.style.transform).toBe('translateX(45px)')
  drag(1)
  expect(indicator.style.transform).toBe('translateX(90px)')
})

test('a tab pressed in the middle of a swipe is the only one drawn as chosen', async () => {
  renderApp(<Feeds />)
  await screen.findByRole('tab', { name: 'Trending' })
  drag(0.8)
  expect(tab('Popular')).toHaveAttribute('data-current')

  await userEvent.click(tab('Coming soon'))
  drag(2)
  settle()
  expect(document.querySelectorAll('[data-current]')).toHaveLength(1)
  expect(tab('Coming soon')).toHaveAttribute('data-current')
})

test('going back before the pager has set off calls off the scroll', async () => {
  renderApp(<Feeds />)
  await userEvent.click(await screen.findByRole('tab', { name: 'Popular' }))
  pager().scrollLeft = 0
  await userEvent.click(tab('Trending'))
  expect(scrolls).toHaveBeenLastCalledWith({ behavior: 'smooth', left: 0 })
})

test('with less motion asked for, a tab snaps', async () => {
  setMedia({ [reducedMotionQuery]: true })
  renderApp(<Feeds />)
  await userEvent.click(await screen.findByRole('tab', { name: 'Popular' }))
  expect(scrolls).toHaveBeenLastCalledWith({ behavior: 'instant', left: WIDTH })
})

test('the swipe hint names the next feed, and stays away once swiped', async () => {
  const { unmount } = renderApp(<Feeds />)
  expect(await screen.findByText('Swipe left for Popular')).toBeVisible()

  // Choosing a tab is not swiping.
  await userEvent.click(tab('Popular'))
  expect(screen.getByText('Swipe left for Coming soon')).toBeVisible()
  settle()
  drag(2)
  settle()
  await waitFor(() => expect(screen.queryByText(/Swipe left/)).not.toBeInTheDocument())

  unmount()
  renderApp(<Feeds />)
  await screen.findByRole('tab', { name: 'Trending' })
  expect(screen.queryByText(/Swipe left/)).not.toBeInTheDocument()
})

test('the hint can be put away, also where nothing can be stored', async () => {
  vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
    throw new Error('refused')
  })
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
    throw new Error('refused')
  })
  renderApp(<Feeds />)
  const hint = (await screen.findByText('Swipe left for Popular')).parentElement as HTMLElement
  await userEvent.click(within(hint).getByRole('button', { name: 'Dismiss' }))
  expect(screen.queryByText(/Swipe left/)).not.toBeInTheDocument()
  expect(tab('Trending')).toHaveFocus()
})
