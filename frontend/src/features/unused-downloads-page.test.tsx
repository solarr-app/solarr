import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type {
  RemovedTransfersResponse,
  UnusedTransferResponse,
  UnusedTransfersResponse,
} from '../api/generated/types.gen'
import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp, sessionFor } from '../test/render'
import { UnusedDownloadsPage } from './unused-downloads-page'

type Recorded = { body: unknown; method: string; path: string }

function row(extra: Partial<UnusedTransferResponse> = {}): UnusedTransferResponse {
  return {
    acquisition: null,
    client: 'qbit',
    client_name: 'qBittorrent',
    handle: 'a'.repeat(40),
    name: 'Arrival.2016.1080p.BluRay.x264-GRP',
    ratio: 1.5,
    seed_goal_met: true,
    size: 8_000_000_000,
    ...extra,
  }
}

const seeding = row({
  handle: 'b'.repeat(40),
  name: 'Heat.1995.1080p.BluRay.x264-GRP',
  ratio: 0.25,
  seed_goal_met: false,
})

function stubHost(
  listing: UnusedTransfersResponse,
  removal?: (body: unknown) => RemovedTransfersResponse,
) {
  const requests: Recorded[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname
      const body = request.method === 'POST' ? await request.clone().json() : null
      requests.push({ body, method: request.method, path })
      if (path === '/api/v1/download-transfers/unused') return Response.json(listing)
      if (path === '/api/v1/download-transfers/remove' && removal !== undefined)
        return Response.json(removal(body))
      return Response.json({ detail: 'no route' }, { status: 404 })
    }),
  )
  return requests
}

afterEach(() => vi.unstubAllGlobals())

test('each unused download states its client, size, ratio and seeding (ADR-0071)', async () => {
  stubHost({
    transfers: [row(), seeding],
    unlisted: [
      {
        client: 'sab',
        client_name: 'SABnzbd',
        reason: 'no category is set, so Solarr cannot tell which of its downloads are its own',
      },
    ],
  })
  const { container } = renderApp(<UnusedDownloadsPage />)

  const rows = await screen.findByTestId('unused-download-rows')
  expect(within(rows).getByText('Arrival.2016.1080p.BluRay.x264-GRP')).toBeInTheDocument()
  expect(within(rows).getAllByText('qBittorrent')).toHaveLength(2)
  expect(within(rows).getByText('Done')).toBeInTheDocument()
  expect(within(rows).getByText('Still seeding')).toBeInTheDocument()
  expect(within(rows).getByText('1.5')).toBeInTheDocument()
  expect(screen.getByText('2 unused downloads')).toBeInTheDocument()
  expect(screen.getByTestId('unlisted-clients')).toHaveTextContent(
    'SABnzbd could not be checked: no category is set',
  )
  await expectNoAccessibilityViolations(container)
})

test('removing one warns while it seeds and sends exactly that download', async () => {
  const requests = stubHost({ transfers: [row(), seeding], unlisted: [] }, () => ({
    failed: 0,
    outcomes: [{ client: 'qbit', error: null, handle: seeding.handle, removed: true }],
    removed: 1,
  }))
  const user = userEvent.setup()
  renderApp(<UnusedDownloadsPage />)

  await user.click(
    await screen.findByRole('button', { name: 'Remove Heat.1995.1080p.BluRay.x264-GRP' }),
  )
  const question = await screen.findByRole('dialog', { name: /Remove Heat\.1995/ })
  expect(question).toHaveTextContent('The download client is still seeding it.')
  await user.click(within(question).getByRole('button', { name: 'Remove with data' }))

  expect(await screen.findByText('Removed 1 of 1 with their data.')).toBeInTheDocument()
  expect(requests.filter((request) => request.method === 'POST')).toEqual([
    {
      body: { transfers: [{ client: 'qbit', handle: seeding.handle }] },
      method: 'POST',
      path: '/api/v1/download-transfers/remove',
    },
  ])
  // The list is read again, since the host decides what is still unused.
  await waitFor(() =>
    expect(requests.filter((request) => request.method === 'GET').length).toBeGreaterThan(1),
  )
})

test('a done download is removed without a seeding warning', async () => {
  stubHost({ transfers: [row()], unlisted: [] })
  const user = userEvent.setup()
  renderApp(<UnusedDownloadsPage />)

  await user.click(
    await screen.findByRole('button', { name: 'Remove Arrival.2016.1080p.BluRay.x264-GRP' }),
  )
  const question = await screen.findByRole('dialog', { name: /Remove Arrival\.2016/ })

  expect(question).not.toHaveTextContent('seeding')
})

test('a selection is removed in one request and every download left is named', async () => {
  const requests = stubHost({ transfers: [row(), seeding], unlisted: [] }, () => ({
    failed: 1,
    outcomes: [
      { client: 'qbit', error: null, handle: row().handle, removed: true },
      { client: 'qbit', error: 'a library file uses it', handle: seeding.handle, removed: false },
    ],
    removed: 1,
  }))
  const user = userEvent.setup()
  renderApp(<UnusedDownloadsPage />)

  await user.click(await screen.findByRole('checkbox', { name: 'Select every unused download' }))
  expect(screen.getByText('2 downloads selected')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Remove them' }))
  const question = await screen.findByRole('dialog', { name: /Remove 2 downloads/ })
  // One of them is still seeding.
  expect(question).toHaveTextContent('even while it is still seeding')
  await user.click(within(question).getByRole('button', { name: 'Remove with data' }))

  expect(await screen.findByText('Removed 1 of 2 with their data.')).toBeInTheDocument()
  expect(
    screen.getByText(
      'Heat.1995.1080p.BluRay.x264-GRP was left in the download client: a library file uses it',
    ),
  ).toBeInTheDocument()
  expect(requests.filter((request) => request.method === 'POST').map((r) => r.body)).toEqual([
    {
      transfers: [
        { client: 'qbit', handle: row().handle },
        { client: 'qbit', handle: seeding.handle },
      ],
    },
  ])
})

test('a role without library.manage reads the list without removing', async () => {
  const requests = stubHost({ transfers: [row()], unlisted: [] })
  const { container } = renderApp(<UnusedDownloadsPage />, { session: sessionFor('viewer') })

  expect(await screen.findByText('Arrival.2016.1080p.BluRay.x264-GRP')).toBeInTheDocument()
  expect(screen.queryByRole('checkbox')).toBeNull()
  expect(screen.queryByRole('button', { name: /Remove/ })).toBeNull()
  await expectNoAccessibilityViolations(container)
  expect(requests.every((request) => request.method === 'GET')).toBe(true)
})

test('with nothing unused the page says the library uses every finished download', async () => {
  stubHost({ transfers: [], unlisted: [] })
  renderApp(<UnusedDownloadsPage />)

  expect(
    await screen.findByText('Every finished download is in use by the library.'),
  ).toBeInTheDocument()
})

test('removing an unused download row keeps focus on the next row instead of document.body', async () => {
  let current = [row(), seeding]
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname
      if (path === '/api/v1/download-transfers/unused')
        return Response.json({ transfers: current, unlisted: [] })
      if (path === '/api/v1/download-transfers/remove') {
        current = [seeding]
        return Response.json({
          failed: 0,
          outcomes: [
            {
              client: 'qbit',
              error: null,
              handle: row().handle,
              name: row().name,
              removed: true,
            },
          ],
          removed: 1,
        })
      }
      return Response.json({ detail: 'no route' }, { status: 404 })
    }),
  )
  const user = userEvent.setup()
  renderApp(<UnusedDownloadsPage />)

  const firstName = row().name ?? ''
  await user.click(await screen.findByRole('button', { name: `Remove ${firstName}` }))
  await user.click(await screen.findByRole('button', { name: 'Remove with data' }))

  await waitFor(() => expect(screen.queryByText(firstName)).not.toBeInTheDocument())
  await waitFor(() => {
    expect(document.activeElement).not.toBe(document.body)
    expect(screen.getByRole('button', { name: `Remove ${seeding.name ?? ''}` })).toHaveFocus()
  })
})
