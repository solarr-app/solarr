import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp, sessionFor } from '../test/render'
import { SceneNumberingPanel } from './scene-numbering-panel'

type Recorded = { body: unknown; method: string; path: string }

function stubHost(enabled: boolean) {
  const requests: Recorded[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname
      const body = request.method === 'PUT' ? await request.clone().json() : null
      requests.push({ body, method: request.method, path })
      if (path !== '/api/v1/settings/scene-numbering')
        return Response.json({ detail: 'no route' }, { status: 404 })
      return Response.json(request.method === 'PUT' ? body : { enabled })
    }),
  )
  return requests
}

afterEach(() => vi.unstubAllGlobals())

test('TheXEM scene numbering starts on, as upstream, and saves disabling it', async () => {
  const requests = stubHost(true)
  const user = userEvent.setup()
  const { container } = renderApp(<SceneNumberingPanel />)

  const enabled = await screen.findByRole('checkbox', {
    name: 'Fetch scene numbering from TheXEM',
  })
  expect(enabled).toBeChecked()
  await expectNoAccessibilityViolations(container)

  await user.click(enabled)
  await user.click(screen.getByRole('button', { name: 'Save scene numbering' }))

  expect(await screen.findByText('Scene numbering saved.')).toBeInTheDocument()
  expect(requests.filter((request) => request.method === 'PUT')).toEqual([
    { body: { enabled: false }, method: 'PUT', path: '/api/v1/settings/scene-numbering' },
  ])
})

test('a viewer reads the TheXEM setting without a form', async () => {
  stubHost(true)
  const { container } = renderApp(<SceneNumberingPanel />, { session: sessionFor('viewer') })

  expect(await screen.findByText('On')).toBeInTheDocument()
  expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})
