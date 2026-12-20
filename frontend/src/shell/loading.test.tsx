import { useQuery, useQueryClient } from '@tanstack/react-query'
import { act, render, screen, waitFor } from '@testing-library/react'
import { useEffect, useState } from 'react'
import { expect, test, vi } from 'vite-plus/test'

import { reducedMotionQuery } from '../design/appearance'
import { setMedia } from '../test/media'
import { renderApp } from '../test/render'
import { LOADER_DELAY_MS } from '../ui'
import { RouteProgress, SessionSplash } from './loading'

/**
 * The shell's loaders: a top-of-page bar while a page's first reads
 * are under way, and the first-load splash while the session resolves. Both
 * wait the shared delay; the in-page skeletons are owned by the ui patterns.
 */

const never = () => new Promise<string>(() => {})

/** A page's read that has never answered. */
function FirstRead() {
  useQuery({ queryFn: never, queryKey: ['loading-test', 'first'] })
  return null
}

/** Data already on screen being refreshed, as a polling page does. */
function Refresh() {
  useQuery({
    initialData: 'shown',
    queryFn: never,
    queryKey: ['loading-test', 'refresh'],
    refetchOnMount: 'always',
    staleTime: 0,
  })
  return null
}

/** A hovered link's prefetch: a read nobody on screen is waiting for. */
function Prefetch() {
  const client = useQueryClient()
  useEffect(() => {
    void client.prefetchQuery({ queryFn: never, queryKey: ['loading-test', 'prefetch'] })
  }, [client])
  return null
}

/** A search the person started, which shows its own pending state. */
function OwnSearch() {
  useQuery({
    meta: { routeProgress: false },
    queryFn: never,
    queryKey: ['loading-test', 'search'],
  })
  return null
}

/** A read that answers when told to, then starts the next one after a pause. */
let answer: () => void = () => undefined
function Chained() {
  const [step, setStep] = useState(1)
  useQuery({
    queryFn: () =>
      new Promise<string>((resolve) => {
        answer = () => {
          resolve('first')
          setTimeout(() => setStep(2), LOADER_DELAY_MS / 2)
        }
      }),
    queryKey: ['loading-test', 'chained', 1],
  })
  useQuery({ enabled: step === 2, queryFn: never, queryKey: ['loading-test', 'chained', 2] })
  return null
}

const bar = () => document.querySelector('[data-route-progress]')

/** Long enough for a bar that was going to appear to have appeared. */
async function pastTheDelay() {
  await act(() => new Promise((resume) => setTimeout(resume, LOADER_DELAY_MS * 2)))
}

test('the route bar runs for a page’s first read once the delay has passed', async () => {
  renderApp(
    <>
      <RouteProgress />
      <FirstRead />
    </>,
  )
  expect(bar()).toBeNull()
  await waitFor(() => expect(bar()).not.toBeNull())
  expect(bar()?.querySelector('[data-indeterminate-bar]')).not.toBeNull()
  expect(bar()?.querySelector('[aria-hidden="true"]')).not.toBeNull()
})

test('refreshing data already on screen does not run the route bar', async () => {
  renderApp(
    <>
      <RouteProgress />
      <Refresh />
    </>,
  )
  await pastTheDelay()
  expect(bar()).toBeNull()
})

test('with less motion asked for, no route bar moves', async () => {
  setMedia({ [reducedMotionQuery]: true })
  renderApp(
    <>
      <RouteProgress />
      <FirstRead />
    </>,
  )
  await pastTheDelay()
  expect(bar()).toBeNull()
})

test('the session splash shows the mark after the delay and announces the wait at once', () => {
  vi.useFakeTimers()
  try {
    const { container } = render(<SessionSplash />)
    expect(screen.getByRole('status')).toHaveTextContent('Opening Solarr…')
    act(() => {
      vi.advanceTimersByTime(LOADER_DELAY_MS - 1)
    })
    expect(container.querySelector('[data-session-splash]')).toBeNull()
    expect(container.querySelector('[data-mark]')).toBeNull()

    act(() => {
      vi.advanceTimersByTime(1)
    })
    expect(container.querySelector('[data-session-splash]')).not.toBeNull()
    expect(container.querySelector('[data-mark]')).toHaveAttribute('aria-hidden', 'true')
    expect(screen.getByRole('status')).toHaveTextContent('Opening Solarr…')
  } finally {
    vi.useRealTimers()
  }
})

test('a prefetch nobody is watching does not run the route bar', async () => {
  renderApp(
    <>
      <RouteProgress />
      <Prefetch />
    </>,
  )
  await pastTheDelay()
  expect(bar()).toBeNull()
})

test('a search the person started does not run the route bar', async () => {
  renderApp(
    <>
      <RouteProgress />
      <OwnSearch />
    </>,
  )
  await pastTheDelay()
  expect(bar()).toBeNull()
})

test('a read that leads straight to the next keeps one bar rather than blinking', async () => {
  renderApp(
    <>
      <RouteProgress />
      <Chained />
    </>,
  )
  await waitFor(() => expect(bar()).not.toBeNull())
  const first = bar()
  act(() => answer())
  // Between the two reads, and after the next starts, it is the same bar.
  await act(() => new Promise((resume) => setTimeout(resume, LOADER_DELAY_MS * 0.75)))
  expect(bar()).toBe(first)
  await pastTheDelay()
  expect(bar()).toBe(first)
})
