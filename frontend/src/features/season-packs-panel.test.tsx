import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { SeasonPacksResponse } from '../api/generated/types.gen'
import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp, sessionFor } from '../test/render'
import { SeasonPacksPanel } from './season-packs-panel'

const path = '/api/v1/settings/season-packs'

/** A host that keeps what it is sent, and the bodies it was sent. */
function stubHost(current: SeasonPacksResponse) {
  const saved: unknown[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      if (new URL(request.url).pathname !== path)
        return Response.json({ detail: 'no route' }, { status: 404 })
      if (request.method !== 'PUT') return Response.json(current)
      const body: unknown = await request.clone().json()
      saved.push(body)
      return Response.json(body)
    }),
  )
  return saved
}

afterEach(() => vi.unstubAllGlobals())

test('every episode is the default, and a share is saved with its percentage', async () => {
  const saved = stubHost({ threshold: 100, upgrade: 'all' })
  const user = userEvent.setup()
  const { container } = renderApp(<SeasonPacksPanel />)

  expect(await screen.findByRole('radio', { name: 'Every episode' })).toBeChecked()
  expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
  const save = screen.getByRole('button', { name: 'Save season pack settings' })
  expect(save).toBeDisabled()

  await user.click(screen.getByRole('radio', { name: 'A share' }))
  const share = screen.getByRole('textbox', { name: 'Share of episodes (%)' })
  await user.clear(share)
  await user.type(share, '101')
  expect(screen.getByText('Enter a whole number from 1 to 100.')).toBeInTheDocument()
  expect(save).toBeDisabled()
  await expectNoAccessibilityViolations(container)

  await user.clear(share)
  await user.type(share, '71')
  expect(
    screen.getByText(/at least 8 must be missing or improved. Up to 2 may be downloaded/),
  ).toBeInTheDocument()
  await user.clear(share)
  await user.type(share, '60')
  expect(
    screen.getByText(/at least 6 must be missing or improved. Up to 4 may be downloaded/),
  ).toBeInTheDocument()
  await user.click(save)

  expect(await screen.findByText('Season pack settings saved.')).toBeInTheDocument()
  expect(saved).toEqual([{ threshold: 60, upgrade: 'threshold' }])
})

test('leaving the share with an unusable percentage saves the last good one', async () => {
  const saved = stubHost({ threshold: 60, upgrade: 'threshold' })
  const user = userEvent.setup()
  renderApp(<SeasonPacksPanel />)

  await user.clear(await screen.findByRole('textbox', { name: 'Share of episodes (%)' }))
  await user.click(screen.getByRole('radio', { name: 'Any episode' }))
  expect(
    screen.getByText('One missing episode is enough, so a whole season may be downloaded for it.'),
  ).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Save season pack settings' }))

  expect(await screen.findByText('Season pack settings saved.')).toBeInTheDocument()
  expect(saved).toEqual([{ threshold: 60, upgrade: 'any' }])
})

test('a role without settings.manage reads the rule without a form', async () => {
  stubHost({ threshold: 60, upgrade: 'threshold' })
  renderApp(<SeasonPacksPanel />, { session: sessionFor('viewer') })

  expect(await screen.findByText('A share')).toBeInTheDocument()
  expect(screen.getByText('60%')).toBeInTheDocument()
  expect(screen.queryByRole('radio')).not.toBeInTheDocument()
})
