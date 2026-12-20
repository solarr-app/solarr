import { screen, waitFor } from '@testing-library/react'
import { expect, test } from 'vite-plus/test'

import { renderApp } from '../test/render'
import { useDocumentTitle, useStatePageTitle, usePageTitleOverride } from './page-title'

/**
 * A tab strip has to be readable.
 *
 * The live run found `document.title` reading "Solarr" on all ten routes and
 * the 404, which makes open tabs indistinguishable and the back button
 * useless. The page's own name comes first.
 */

function Page({ title }: Readonly<{ title: string | null }>) {
  useStatePageTitle(title)
  const stated = usePageTitleOverride()
  useDocumentTitle(stated ?? 'Library', 'Solarr')
  return <p>{stated ?? 'no page title'}</p>
}

test('a page that names itself names the tab too', async () => {
  renderApp(<Page title="Breaking Bad (2008)" />)

  // The harness renders the shell's single heading from the same context.
  expect(await screen.findByRole('heading', { level: 1 })).toHaveTextContent('Breaking Bad (2008)')
  await waitFor(() => {
    expect(document.title).toBe('Breaking Bad (2008) · Solarr')
  })
})

test('a page that states nothing leaves the route to name the tab', async () => {
  renderApp(<Page title={null} />)

  expect(await screen.findByText('no page title')).toBeInTheDocument()
  expect(document.title).toBe('Library · Solarr')
})
