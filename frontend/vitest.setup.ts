import '@testing-library/jest-dom/vitest'

import { cleanup, configure } from '@testing-library/react'
import { afterAll, afterEach, beforeEach, vi } from 'vite-plus/test'

import { assertNoIdentifiersShown, watchIdentifiers } from './src/test/identifier-tripwire'
import { installMatchMedia, resetMedia } from './src/test/media'

// How long a `findBy` or `waitFor` waits before it fails. The default second is
// shorter than a page's first render on a small CI runner.
configure({ asyncUtilTimeout: 5_000 })

class ResizeObserverStub {
  observe() {
    return undefined
  }
  unobserve() {
    return undefined
  }
  disconnect() {
    return undefined
  }
}

beforeEach(() => {
  installMatchMedia()
  // React Aria overlays and listboxes use all three; jsdom ships none of them.
  globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver
  if (!('scrollIntoView' in Element.prototype)) {
    Object.defineProperty(Element.prototype, 'scrollIntoView', {
      value: () => undefined,
      writable: true,
    })
  }
  vi.stubGlobal('scrollTo', () => undefined)
  watchIdentifiers()
})

afterEach(() => {
  try {
    // While the last render is still mounted.
    assertNoIdentifiersShown()
  } finally {
    // Explicit: these tests import `test` and `expect`, so Testing Library's
    // automatic cleanup hook is not registered for us.
    cleanup()
    // A pending button announces itself through React Aria's document-wide
    // live region, by reference to its own id. The region outlives
    // the render, so empty it like React Aria's `clearAnnouncer`; a reference
    // to an unmounted button would read as an unnamed image to the next axe run.
    for (const log of document.querySelectorAll('[data-live-announcer] [role="log"]'))
      log.replaceChildren()
    resetMedia()
    globalThis.localStorage?.clear()
    document.documentElement.removeAttribute('data-theme')
    document.documentElement.removeAttribute('data-density')
    document.documentElement.removeAttribute('data-motion')
  }
})

afterAll(() => {
  // Detach React Aria's document-wide live announcer before jsdom tears down
  // `document`, so any pending 100ms Safari-workaround timer sees
  // `isAttached() === false` instead of throwing `document is not defined`.
  for (const announcer of document.querySelectorAll('[data-live-announcer]')) announcer.remove()
})
