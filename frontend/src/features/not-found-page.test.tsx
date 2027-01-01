import { screen } from '@testing-library/react'
import { expect, test } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp, sessionFor } from '../test/render'
import { NotFoundPage } from './not-found-page'

/**
 * The router's answer to a wrong address.
 *
 * Reached only through `defaultNotFoundComponent`, so nothing else exercises
 * it: a regression here shows up as an unstyled dead end with no way back, and
 * only for the reader who mistyped a URL.
 */

test('a wrong address is answered in the shell, with a way home', async () => {
  const { container } = renderApp(<NotFoundPage />)

  expect(await screen.findByRole('heading', { level: 1, name: 'Not found' })).toBeInTheDocument()
  expect(screen.getByText(/This host has no page at that address/)).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Go to the home page' })).toHaveAttribute(
    'href',
    expect.stringMatching(/^\/library(\?|$)/),
  )
  await expectNoAccessibilityViolations(container)
})

test('a requester on a wrong address is sent home to Discover', async () => {
  renderApp(<NotFoundPage />, { session: sessionFor('requester') })

  expect(await screen.findByRole('heading', { level: 1, name: 'Not found' })).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Go to the home page' })).toHaveAttribute(
    'href',
    '/discover',
  )
})
