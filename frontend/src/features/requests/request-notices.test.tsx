import { QueryClient } from '@tanstack/react-query'
import { act, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { notifyRequestRemoved, startRequestJob, updateRequestJob } from '../../api/request-jobs'
import { renderApp, sessionFor } from '../../test/render'
import { RequestNotices } from './request-notices'

afterEach(() => {
  vi.unstubAllGlobals()
})

test('a submitted request shows a confirmation notice without polling and can be dismissed', async () => {
  const fetchSpy = vi.fn()
  vi.stubGlobal('fetch', fetchSpy)

  const user = userEvent.setup()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  renderApp(<RequestNotices />, { queryClient, session: sessionFor('requester') })

  let jobId = ''
  act(() => {
    jobId = startRequestJob(queryClient, { partsCount: 0, title: 'Dune' })
  })
  expect(await screen.findByText('Requesting Dune…')).toBeInTheDocument()
  expect(document.querySelector('[data-indeterminate-bar]')).toBeInTheDocument()

  act(() => {
    updateRequestJob(queryClient, jobId, { phase: 'requested' })
  })
  expect(await screen.findByText('Requested Dune')).toBeInTheDocument()
  expect(document.querySelector('[data-indeterminate-bar]')).toBeNull()
  expect(fetchSpy).not.toHaveBeenCalled()

  await user.click(screen.getByRole('button', { name: 'Dismiss' }))
  await waitFor(() => expect(screen.queryByText('Requested Dune')).not.toBeInTheDocument())
})

test('removing a request shows a confirmation notice naming the title and season', async () => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  renderApp(<RequestNotices />, { queryClient, session: sessionFor('requester') })

  act(() => {
    notifyRequestRemoved(queryClient, { partLabel: 'Season 2', title: 'Severance' })
  })
  expect(await screen.findByText('Removed request for Severance (Season 2)')).toBeInTheDocument()
})
