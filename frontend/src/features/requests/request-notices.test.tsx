import { QueryClient } from '@tanstack/react-query'
import { act, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { startRequestJob, updateRequestJob } from '../../api/request-jobs'
import { renderApp, sessionFor } from '../../test/render'
import { REQUEST_JOB_POLL_MS, RequestNotices } from './request-notices'

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

test('a submitted request shows searching progress and settles to its outcome when found', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
  let status: 'searching' | 'downloading' = 'searching'
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const url = new URL(request.url)
      if (url.pathname === '/api/v1/requests/mine') {
        return Response.json([
          {
            expected: null,
            files: 0,
            id: 42,
            items: 1,
            kind: 'movie',
            namespace: 'tmdb',
            part: null,
            part_label: null,
            requested_at: '2026-12-30T10:00:00Z',
            so_far: false,
            status,
            title: 'Dune',
            value: '438631',
            year: 2021,
          },
        ])
      }
      return Response.json([])
    }),
  )

  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  renderApp(<RequestNotices />, { queryClient, session: sessionFor('requester') })
  let jobId = ''
  act(() => {
    jobId = startRequestJob(queryClient, { kind: 'movie', partsCount: 0, title: 'Dune' })
  })
  expect(await screen.findByText('Requesting Dune…')).toBeInTheDocument()

  act(() => {
    updateRequestJob(queryClient, jobId, { phase: 'searching', rowIds: [42] })
  })
  expect(await screen.findByText('Searching for Dune…')).toBeInTheDocument()
  expect(document.querySelector('[data-indeterminate-bar]')).toBeInTheDocument()

  status = 'downloading'
  await act(() => vi.advanceTimersByTimeAsync(REQUEST_JOB_POLL_MS + 50))
  expect(await screen.findByText('Downloading Dune')).toBeInTheDocument()
  expect(document.querySelector('[data-indeterminate-bar]')).toBeNull()

  await user.click(screen.getByRole('button', { name: 'Dismiss' }))
  await waitFor(() => expect(screen.queryByText('Downloading Dune')).not.toBeInTheDocument())
})
