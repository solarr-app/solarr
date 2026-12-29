import { QueryClient } from '@tanstack/react-query'
import { act, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { LibraryRemovalResponse } from '../api/generated/types.gen'
import { REMOVAL_POLL_MS, useStartRemoval } from '../api/removals'
import { expectNoAccessibilityViolations } from '../test/axe'
import { removal, removalTitle } from '../test/removal'
import { renderApp } from '../test/render'
import { Button, TOAST_MS } from '../ui'
import { RemovalNotices } from './removal-notices'

type Listing = () => Response | Promise<Response>

/** A host whose list of removals is whatever `answer` last said. */
function stubHost(
  first: readonly LibraryRemovalResponse[],
  /** What the host answers for one removal asked by id; it knows none unless given. */
  known: Readonly<Record<string, LibraryRemovalResponse | Response>> = {},
) {
  let listing: Listing = () => Response.json(first)
  const started: LibraryRemovalResponse[] = []
  let asked = 0
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      const path = new URL(request.url).pathname
      const one = known[path.replace('/api/v1/library-removals/', '')]
      if (one !== undefined)
        return Promise.resolve(one instanceof Response ? one.clone() : Response.json(one))
      if (path !== '/api/v1/library-removals')
        return Promise.resolve(Response.json({ detail: 'no route' }, { status: 404 }))
      if (request.method === 'POST')
        return Promise.resolve(Response.json(started.shift(), { status: 202 }))
      asked += 1
      return Promise.resolve(listing())
    }),
  )
  return {
    answer: (next: readonly LibraryRemovalResponse[]) => {
      listing = () => Response.json(next)
    },
    answerWith: (next: Listing) => {
      listing = next
    },
    asked: () => asked,
    startAnswers: (next: LibraryRemovalResponse) => started.push(next),
  }
}

function Start() {
  const start = useStartRemoval()
  return (
    <Button onPress={() => start.mutate({ deleteFiles: true, targets: ['tv/show'] })}>Start</Button>
  )
}

function mount() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const view = renderApp(
    <>
      <Start />
      <RemovalNotices />
    </>,
    { queryClient },
  )
  return { ...view, queryClient }
}

async function advance(milliseconds: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(milliseconds)
  })
}

const running = (id = 'one') =>
  removal(id, 'running', [
    removalTitle('tv/show', 'The Show', { files_done: 120, files_total: 500, state: 'removing' }),
  ])
const removed = (id = 'one') =>
  removal(id, 'finished', [removalTitle('tv/show', 'The Show', { state: 'removed' })])

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

test('a running removal says how far it is, and a clean finish passes by itself', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const host = stubHost([running()])
  const { container } = mount()

  expect(await screen.findByText('Removing The Show')).toBeInTheDocument()
  expect(screen.getByText('120 of 500 files deleted')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)

  host.answer([removed()])
  await advance(REMOVAL_POLL_MS)
  expect(await screen.findByText('The Show was removed.')).toBeInTheDocument()
  expect(screen.queryByText('Removing The Show')).not.toBeInTheDocument()

  await advance(TOAST_MS + 100)
  expect(screen.queryByText('The Show was removed.')).not.toBeInTheDocument()
  const settled = host.asked()
  await advance(REMOVAL_POLL_MS * 3)
  expect(host.asked()).toBe(settled)
})

test('several titles count the one being removed, and name its files', async () => {
  stubHost([
    removal('one', 'running', [
      removalTitle('movie/film', 'Film', { state: 'removed' }),
      removalTitle('tv/show', 'The Show', { files_done: 2, files_total: 9, state: 'removing' }),
      removalTitle('tv/other', 'Other'),
    ]),
    removal('two', 'running', [removalTitle('tv/later', 'Later')]),
  ])
  mount()

  expect(await screen.findByText('Removing 2 of 3 titles')).toBeInTheDocument()
  expect(screen.getByText('The Show: 2 of 9 files deleted')).toBeInTheDocument()
  // Removals run in turn: the second has not begun.
  expect(screen.getByText('Waiting to remove Later')).toBeInTheDocument()
})

test('a failure names the title, file and reason, and stays until dismissed', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
  const host = stubHost([running()])
  mount()
  await screen.findByText('Removing The Show')

  host.answer([
    removal('one', 'finished', [
      removalTitle('movie/film', 'Film', { state: 'removed' }),
      removalTitle('tv/show', 'The Show', {
        error: '1 managed file could not be deleted',
        failed_files: [
          {
            error: 'read-only file system',
            item: 's01e01',
            parts: [],
            path: '/tv/show/one.mkv',
            record_removed: false,
            removed: false,
            status: 'failed',
          },
        ],
        state: 'failed',
      }),
    ]),
  ])
  await advance(REMOVAL_POLL_MS)

  expect(await screen.findByText('1 of 2 titles were removed.')).toBeInTheDocument()
  expect(screen.getByText('The Show: 1 managed file could not be deleted')).toBeInTheDocument()
  expect(screen.getByText('/tv/show/one.mkv: read-only file system')).toBeInTheDocument()
  await advance(TOAST_MS * 2)
  expect(screen.getByText('1 of 2 titles were removed.')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Dismiss' }))
  expect(screen.queryByText('1 of 2 titles were removed.')).not.toBeInTheDocument()
})

test('a removal that finished before the page opened is not news', async () => {
  const host = stubHost([removed('old'), running('new')])
  mount()

  expect(await screen.findByText('Removing The Show')).toBeInTheDocument()
  expect(screen.queryByText('The Show was removed.')).not.toBeInTheDocument()
  expect(host.asked()).toBe(1)
})

test('a removal the host no longer knows is said to have stopped; a failed read is not', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const host = stubHost([running()])
  mount()
  await screen.findByText('Removing The Show')
  const stopped = /The removal stopped because Solarr restarted/

  host.answerWith(() => Response.json({ detail: 'starting' }, { status: 503 }))
  await advance(REMOVAL_POLL_MS * 2)
  expect(screen.getByText('Removing The Show')).toBeInTheDocument()
  expect(screen.queryByText(stopped)).not.toBeInTheDocument()

  host.answer([])
  await advance(REMOVAL_POLL_MS * 2)
  expect(await screen.findByText(stopped)).toBeInTheDocument()
  expect(screen.queryByText('Removing The Show')).not.toBeInTheDocument()
  await advance(TOAST_MS * 2)
  expect(screen.getByText(stopped)).toBeInTheDocument()
})

test('a list read asked before a removal started does not make it look stopped', async () => {
  const host = stubHost([])
  let answerOld: (response: Response) => void = () => undefined
  host.answerWith(() => new Promise<Response>((resolve) => (answerOld = resolve)))
  host.startAnswers(running())
  mount()
  await waitFor(() => expect(host.asked()).toBe(1))

  const old = answerOld
  host.answer([running()])
  await userEvent.click(screen.getByRole('button', { name: 'Start' }))
  expect(await screen.findByText('Removing The Show')).toBeInTheDocument()
  await act(async () => old(Response.json([])))
  await waitFor(() => expect(host.asked()).toBeGreaterThan(1))

  expect(screen.getByText('Removing The Show')).toBeInTheDocument()
  expect(screen.queryByText(/The removal stopped/)).not.toBeInTheDocument()
})

test('a removal over before it is next read still reports its outcome', async () => {
  const host = stubHost([])
  host.startAnswers(running())
  mount()
  await waitFor(() => expect(host.asked()).toBe(1))
  host.answer([removed()])
  await userEvent.click(screen.getByRole('button', { name: 'Start' }))

  expect(await screen.findByText('The Show was removed.')).toBeInTheDocument()
})

test('a finish refreshes what named the titles and forgets the removed ones', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const host = stubHost([running()])
  const { queryClient } = mount()
  await screen.findByText('Removing The Show')
  const stale = [
    'library',
    'calendar',
    'history',
    'wanted',
    'release-candidates',
    'metadata-search',
  ]
  for (const scope of stale) queryClient.setQueryData([scope, 'page'], {})
  queryClient.setQueryData(['target', 'tv', 'show'], {})
  queryClient.setQueryData(['target', 'tv', 'kept'], {})

  host.answer([
    removal('one', 'finished', [
      removalTitle('tv/show', 'The Show', { state: 'removed' }),
      removalTitle('tv/kept', 'Kept', { error: 'refused', state: 'failed' }),
    ]),
  ])
  await advance(REMOVAL_POLL_MS)
  await screen.findByText('1 of 2 titles were removed.')

  for (const scope of stale)
    expect(queryClient.getQueryState([scope, 'page'])?.isInvalidated, scope).toBe(true)
  expect(queryClient.getQueryState(['target', 'tv', 'show'])).toBeUndefined()
  expect(queryClient.getQueryState(['target', 'tv', 'kept'])?.isInvalidated).toBe(true)
})

test('the removal the host works on is the one said to run, whichever was seen first', async () => {
  const host = stubHost([])
  mount()
  await waitFor(() => expect(host.asked()).toBe(1))

  // Started elsewhere, and not read here before this tab starts its own.
  const elsewhere = {
    ...removal('r1', 'running', [removalTitle('movie/film', 'A Film', { state: 'removing' })]),
    created: '2026-12-27T11:59:00+00:00',
  }
  const own = removal('r2', 'running', [removalTitle('tv/show', 'B Show')])
  host.startAnswers(own)
  host.answer([elsewhere, own])
  await userEvent.click(screen.getByRole('button', { name: 'Start' }))

  expect(await screen.findByText('Removing A Film')).toBeInTheDocument()
  expect(screen.getByText('Waiting to remove B Show')).toBeInTheDocument()
})

test('a removal the list leaves out is asked for before it is called stopped', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const host = stubHost([running()], { one: removed() })
  mount()
  await screen.findByText('Removing The Show')

  host.answer([])
  await advance(REMOVAL_POLL_MS * 2)

  expect(await screen.findByText('The Show was removed.')).toBeInTheDocument()
  expect(screen.queryByText(/The removal stopped/)).not.toBeInTheDocument()
})

test('a finished removal the list names only in part is reported whole', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const titles = (state: 'pending' | 'removed') => [
    removalTitle('tv/show', 'The Show', { state }),
    removalTitle('audiobook/book', 'The Book', { state }),
  ]
  const whole = removal('one', 'finished', titles('removed'))
  const host = stubHost([removal('one', 'running', titles('pending'))], { one: whole })
  mount()
  await screen.findByRole('status')

  host.answer([{ ...whole, titles: whole.titles.slice(0, 1) }])
  await advance(REMOVAL_POLL_MS * 2)

  expect(await screen.findByText(/2 of 2/)).toBeInTheDocument()
})

test('a removal that cannot be asked for is followed until the host answers', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const known = { one: Response.json({ detail: 'starting' }, { status: 503 }) } as Record<
    string,
    LibraryRemovalResponse | Response
  >
  const host = stubHost([running()], known)
  mount()
  await screen.findByText('Removing The Show')

  // Nothing listed runs, so the list is not asked again.
  host.answer([])
  await advance(REMOVAL_POLL_MS * 3)
  expect(screen.getByText('Removing The Show')).toBeInTheDocument()
  expect(screen.queryByText(/The removal stopped/)).not.toBeInTheDocument()

  known.one = removed()
  await advance(REMOVAL_POLL_MS * 2)
  expect(await screen.findByText('The Show was removed.')).toBeInTheDocument()
})

test('a page that is gone asks no more', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const host = stubHost([running()], {
    one: Response.json({ detail: 'starting' }, { status: 503 }),
  })
  const view = mount()
  await screen.findByText('Removing The Show')
  host.answer([])
  await advance(REMOVAL_POLL_MS * 3)
  const byId = () =>
    vi
      .mocked(fetch)
      .mock.calls.filter(([request]) => (request as Request).url.endsWith('/library-removals/one'))
      .length
  expect(byId()).toBeGreaterThan(1)

  view.unmount()
  const asked = byId()
  await advance(REMOVAL_POLL_MS * 5)
  expect(byId()).toBe(asked)
})
