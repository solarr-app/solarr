import { screen } from '@testing-library/react'
import { expect, test } from 'vite-plus/test'

import type { OwnRequest, RequestHolding } from '../../api/reads'
import { renderApp, sessionFor } from '../../test/render'
import { HoldingMark, RequestStatusLabel } from './request-status'

function ownRequest(overrides: Partial<OwnRequest> = {}): OwnRequest {
  return {
    coverAspect: 'poster',
    expected: null,
    hasPoster: false,
    overview: '',
    files: 0,
    id: 1,
    items: 1,
    kind: 'movie',
    namespace: 'tmdb',
    part: null,
    partLabel: null,
    progress: null,
    requestedAt: '2026-12-20T10:00:00Z',
    soFar: false,
    status: 'searching',
    title: 'Dune: Part Two',
    value: '693134',
    year: 2024,
    ...overrides,
  }
}

test('every request status renders its exact text, never by colour alone', async () => {
  const cases: readonly { label: string | RegExp; request: OwnRequest }[] = [
    {
      label: 'Available',
      request: ownRequest({ files: 1, items: 1, soFar: false, status: 'available' }),
    },
    {
      label: 'Available so far',
      request: ownRequest({
        files: 4,
        items: 8,
        kind: 'series',
        part: 'season:2',
        partLabel: 'Season 2',
        soFar: true,
        status: 'available',
      }),
    },
    {
      label: 'On hold · Ask your admin.',
      request: ownRequest({ status: 'on_hold' }),
    },
    {
      label: 'Downloading',
      request: ownRequest({ status: 'downloading' }),
    },
    {
      label: 'Searching',
      request: ownRequest({ status: 'searching' }),
    },
    {
      label: 'Partly available',
      request: ownRequest({
        files: 6,
        items: 10,
        kind: 'series',
        part: 'season:1',
        partLabel: 'Season 1',
        status: 'partly_available',
      }),
    },
    {
      label: /^Not out yet · .*2027/,
      request: ownRequest({ expected: '2027-03-04', status: 'not_out_yet' }),
    },
    {
      label: 'Not out yet',
      request: ownRequest({ expected: null, status: 'not_out_yet' }),
    },
    {
      label: 'Not found yet',
      request: ownRequest({ status: 'not_found_yet' }),
    },
    {
      label: 'Removed',
      request: ownRequest({ files: 0, items: 0, status: 'removed' }),
    },
  ]

  for (const entry of cases) {
    const view = renderApp(<RequestStatusLabel request={entry.request} />, {
      session: sessionFor('requester'),
    })
    expect(await screen.findByText(entry.label)).toBeInTheDocument()
    view.unmount()
  }
})

test('downloading status renders transfer progress bar and percentage when observed', async () => {
  renderApp(
    <RequestStatusLabel request={ownRequest({ progress: 0.42, status: 'downloading' })} />,
    { session: sessionFor('requester') },
  )
  expect(await screen.findByText('Downloading')).toBeInTheDocument()
  expect(screen.getByText('42%')).toBeInTheDocument()
  expect(screen.getByRole('progressbar', { name: 'Downloading' })).toHaveAttribute(
    'aria-valuenow',
    '42',
  )
})

test('a season status adds its episode count beside the status, singular and plural', async () => {
  const plural = renderApp(
    <RequestStatusLabel
      request={ownRequest({
        files: 6,
        items: 10,
        kind: 'series',
        part: 'season:2',
        partLabel: 'Season 2',
        status: 'on_hold',
      })}
    />,
    { session: sessionFor('requester') },
  )
  expect(await screen.findByText('On hold · Ask your admin.')).toBeInTheDocument()
  expect(screen.getByText('6 of 10 episodes')).toBeInTheDocument()
  plural.unmount()

  renderApp(
    <RequestStatusLabel
      request={ownRequest({
        files: 1,
        items: 1,
        kind: 'series',
        part: 'season:1',
        partLabel: 'Season 1',
        status: 'available',
      })}
    />,
    { session: sessionFor('requester') },
  )
  expect(await screen.findByText('Available')).toBeInTheDocument()
  expect(screen.getByText('1 of 1 episode')).toBeInTheDocument()
})

test('availability marks render Available, Available so far, and Partly available with optional season count', async () => {
  const holdings: readonly {
    count?: string
    holding: RequestHolding
    label: string
    showEpisodeCount?: boolean
  }[] = [
    {
      holding: { files: 1, items: 1, soFar: false, status: 'available' },
      label: 'Available',
    },
    {
      holding: { files: 4, items: 10, soFar: true, status: 'available' },
      label: 'Available so far',
    },
    {
      count: '6 of 10 episodes',
      holding: { files: 6, items: 10, soFar: false, status: 'partly_available' },
      label: 'Partly available',
      showEpisodeCount: true,
    },
  ]

  for (const entry of holdings) {
    const view = renderApp(
      <HoldingMark holding={entry.holding} showEpisodeCount={entry.showEpisodeCount} />,
      { session: sessionFor('requester') },
    )
    expect(await screen.findByText(entry.label)).toBeInTheDocument()
    if (entry.count !== undefined) {
      expect(screen.getByText(entry.count)).toBeInTheDocument()
    }
    view.unmount()
  }
})
