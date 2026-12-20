import { act } from '@testing-library/react'
import { StrictMode } from 'react'
import { hydrateRoot } from 'react-dom/client'
import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { useHydrated } from './hydration'

/**
 * The prerendered shell and the browser's first render have to agree.
 *
 * The live run found React error #418 — a text mismatch — on every
 * authenticated route, because one prerendered document carried one route's
 * heading. This asserts the mechanism that keeps route-dependent text out of
 * it: a server render states nothing, and the text arrives after hydration
 * without React reporting a mismatch.
 */

function Heading({ title }: Readonly<{ title: string }>) {
  const hydrated = useHydrated()
  return <h1>{hydrated ? title : ''}</h1>
}

afterEach(() => {
  vi.restoreAllMocks()
})

test('hydrating the prerendered markup reports no mismatch and then names the page', async () => {
  const errors = vi.spyOn(console, 'error').mockImplementation(() => {})
  const container = document.createElement('div')
  container.innerHTML = renderToStaticMarkup(<Heading title="Queue" />)
  expect(container.innerHTML).toBe('<h1></h1>')
  document.body.append(container)

  await act(async () => {
    hydrateRoot(
      container,
      <StrictMode>
        <Heading title="Queue" />
      </StrictMode>,
    )
  })

  expect(container.querySelector('h1')?.textContent).toBe('Queue')
  const reported = errors.mock.calls.map((call) => String(call[0])).join('\n')
  expect(reported).not.toMatch(/hydrat/i)
  expect(reported).not.toMatch(/#418/)
})
