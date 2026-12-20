import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { StalledDownloadsResponse } from '../api/generated/types.gen'
import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp, sessionFor } from '../test/render'
import { StalledDownloadsPanel } from './stalled-downloads-panel'

type Recorded = { body: unknown; method: string; path: string }

const off: StalledDownloadsResponse = { enabled: false, timeout_minutes: 60 }

function stubHost(current: StalledDownloadsResponse, put?: (body: unknown) => Response) {
  const requests: Recorded[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname
      const body = request.method === 'PUT' ? await request.clone().json() : null
      requests.push({ body, method: request.method, path })
      if (path !== '/api/v1/settings/stalled-downloads')
        return Response.json({ detail: 'no route' }, { status: 404 })
      return request.method === 'PUT' && put !== undefined ? put(body) : Response.json(current)
    }),
  )
  return requests
}

afterEach(() => vi.unstubAllGlobals())

test('stalled download handling starts off and saves both values', async () => {
  const requests = stubHost(off, (body) => Response.json(body))
  const user = userEvent.setup()
  const { container } = renderApp(<StalledDownloadsPanel />)

  const enabled = await screen.findByRole('checkbox', {
    name: 'Fail and replace stalled downloads',
  })
  expect(enabled).not.toBeChecked()
  const timeout = screen.getByRole('textbox', { name: 'After (minutes) without progress' })
  expect(timeout).toHaveValue('60')
  await expectNoAccessibilityViolations(container)

  await user.click(enabled)
  await user.clear(timeout)
  await user.type(timeout, '90')
  await user.click(screen.getByRole('button', { name: 'Save stalled download settings' }))

  expect(await screen.findByText('Stalled download settings saved.')).toBeInTheDocument()
  expect(requests.filter((request) => request.method === 'PUT')).toEqual([
    {
      body: { enabled: true, timeout_minutes: 90 },
      method: 'PUT',
      path: '/api/v1/settings/stalled-downloads',
    },
  ])
})

test('a timeout outside the host range is refused before anything is sent', async () => {
  const requests = stubHost(off)
  const user = userEvent.setup()
  renderApp(<StalledDownloadsPanel />)

  const timeout = await screen.findByRole('textbox', { name: 'After (minutes) without progress' })
  await user.clear(timeout)
  await user.type(timeout, '14')

  expect(screen.getByText('Enter a whole number from 15 to 1440.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Save stalled download settings' })).toBeDisabled()
  await user.clear(timeout)
  await user.type(timeout, '1441')
  expect(screen.getByText('Enter a whole number from 15 to 1440.')).toBeInTheDocument()
  expect(requests.filter((request) => request.method === 'PUT')).toEqual([])
})

test('a role without settings.manage reads the values without a form', async () => {
  const requests = stubHost({ enabled: true, timeout_minutes: 120 })
  const { container } = renderApp(<StalledDownloadsPanel />, { session: sessionFor('viewer') })

  expect(await screen.findByText('120 minutes')).toBeInTheDocument()
  expect(screen.getByText('On')).toBeInTheDocument()
  expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
  expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
  expect(requests.filter((request) => request.method === 'PUT')).toEqual([])
  await expectNoAccessibilityViolations(container)
})
