import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp, sessionFor } from '../test/render'
import { UnmonitorDeletedPanel } from './unmonitor-deleted-panel'

type Recorded = { body: unknown; method: string; path: string }

function stubHost(enabled: boolean) {
  const requests: Recorded[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname
      const body = request.method === 'PUT' ? await request.clone().json() : null
      requests.push({ body, method: request.method, path })
      if (path !== '/api/v1/settings/unmonitor-deleted')
        return Response.json({ detail: 'no route' }, { status: 404 })
      return Response.json(request.method === 'PUT' ? body : { enabled })
    }),
  )
  return requests
}

afterEach(() => vi.unstubAllGlobals())

test('unmonitoring deleted items starts off, as upstream, and saves the choice', async () => {
  const requests = stubHost(false)
  const user = userEvent.setup()
  const { container } = renderApp(<UnmonitorDeletedPanel />)

  const enabled = await screen.findByRole('checkbox', { name: 'Unmonitor deleted items' })
  expect(enabled).not.toBeChecked()
  await expectNoAccessibilityViolations(container)

  await user.click(enabled)
  await user.click(screen.getByRole('button', { name: 'Save deleted files' }))

  expect(await screen.findByText('Deleted files saved.')).toBeInTheDocument()
  expect(requests.filter((request) => request.method === 'PUT')).toEqual([
    { body: { enabled: true }, method: 'PUT', path: '/api/v1/settings/unmonitor-deleted' },
  ])
})

test('a viewer reads the value without a form', async () => {
  stubHost(true)
  const { container } = renderApp(<UnmonitorDeletedPanel />, { session: sessionFor('viewer') })

  expect(await screen.findByText('On')).toBeInTheDocument()
  expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})
