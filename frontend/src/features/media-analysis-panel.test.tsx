import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { MediaAnalysisResponse } from '../api/generated/types.gen'
import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp, sessionFor } from '../test/render'
import { MediaAnalysisPanel } from './media-analysis-panel'

type Recorded = { body: unknown; method: string; path: string }

function stubHost(current: MediaAnalysisResponse) {
  const requests: Recorded[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname
      const body = request.method === 'PUT' ? await request.clone().json() : null
      requests.push({ body, method: request.method, path })
      if (path !== '/api/v1/settings/media-analysis')
        return Response.json({ detail: 'no route' }, { status: 404 })
      return request.method === 'PUT'
        ? Response.json({ ...current, enabled: (body as { enabled: boolean }).enabled })
        : Response.json(current)
    }),
  )
  return requests
}

afterEach(() => vi.unstubAllGlobals())

test('file analysis starts on, names the ffprobe found and saves the choice', async () => {
  const requests = stubHost({ enabled: true, ffprobe: '/usr/bin/ffprobe' })
  const user = userEvent.setup()
  const { container } = renderApp(<MediaAnalysisPanel />)

  const enabled = await screen.findByRole('checkbox', { name: 'Analyse video files' })
  expect(enabled).toBeChecked()
  expect(screen.getByText('Files are read with /usr/bin/ffprobe.')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)

  await user.click(enabled)
  await user.click(screen.getByRole('button', { name: 'Save file analysis' }))

  expect(await screen.findByText('File analysis saved.')).toBeInTheDocument()
  expect(requests.filter((request) => request.method === 'PUT')).toEqual([
    { body: { enabled: false }, method: 'PUT', path: '/api/v1/settings/media-analysis' },
  ])
})

test('a host without ffprobe says so, and a viewer reads the values without a form', async () => {
  stubHost({ enabled: true, ffprobe: null })
  const { container } = renderApp(<MediaAnalysisPanel />, { session: sessionFor('viewer') })

  expect(await screen.findByText(/ffprobe was not found on this host/)).toBeInTheDocument()
  expect(screen.getByText('On')).toBeInTheDocument()
  expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})
