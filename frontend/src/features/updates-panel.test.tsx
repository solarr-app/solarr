import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp, sessionFor } from '../test/render'
import { UpdatesPanel } from './updates-panel'

/** What a person is told about newer releases, and the notes' Markdown (ADR-0087). */

const notes = `
Read [the setup](https://github.com/solarr-app/solarr/blob/v0.5.0/docs/setup.md)
first.

### Added

- **Settings → Media** holds \`ffprobe\` and wraps
  onto a second line.
- See [a script](javascript:alert(1)) <img src=x onerror=alert(1)>

### Fixed

- One fix for *Dual Audio*, 2 * 3.

Back up first.
`

function release(version: string, body = notes) {
  return {
    notes: body,
    published_at: '2026-12-26T10:00:00Z',
    url: `https://github.com/solarr-app/solarr/releases/tag/v${version}`,
    version,
  }
}

function report(extra: Readonly<Record<string, unknown>> = {}) {
  return {
    checked_at: '2026-12-27T10:00:00Z',
    current_version: '0.4.0',
    development: false,
    failed: false,
    latest_published_at: '2026-12-26T10:00:00Z',
    latest_version: '0.5.0',
    releases: [release('0.5.0'), release('0.4.1')],
    status: 'available',
    ...extra,
  }
}

const off = {
  checked_at: null,
  latest_published_at: null,
  latest_version: null,
  releases: [],
  status: 'off',
}

function stubHost(read: () => Response, save?: (enabled: boolean) => Response) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname
      if (request.method === 'GET' && path === '/api/v1/diagnostics/updates') return read()
      if (request.method === 'PUT' && path === '/api/v1/settings/update-check' && save)
        return save(((await request.json()) as { enabled: boolean }).enabled)
      return Response.json({ detail: 'no route' }, { status: 404 })
    }),
  )
}

afterEach(() => vi.unstubAllGlobals())

test('a newer release is announced and its notes wait until they are asked for', async () => {
  stubHost(() => Response.json(report()))
  const { container } = renderApp(<UpdatesPanel />)

  expect(await screen.findByText('Update available')).toBeInTheDocument()
  const facts = screen.getByTestId('update-facts')
  expect(facts).toHaveTextContent('Running 0.4.0')
  expect(facts).toHaveTextContent('Latest release 0.5.0')
  const whatsNew = screen.getByRole('button', { name: "What's new 2 releases" })
  expect(whatsNew).toHaveAttribute('aria-expanded', 'false')
  expect(screen.queryByText(/^One fix/)).not.toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'How to upgrade' })).toHaveAttribute(
    'href',
    'https://github.com/solarr-app/solarr/blob/main/docs/installation.md#upgrade',
  )
  expect(screen.getByRole('link', { name: 'Source code' })).toHaveAttribute(
    'href',
    'https://github.com/solarr-app/solarr',
  )

  await userEvent.setup().click(whatsNew)
  // Every release missed, newest first.
  const versions = screen.getAllByRole('heading', { level: 4 })
  expect(versions.map((heading) => heading.textContent.slice(0, 5))).toEqual(['0.5.0', '0.4.1'])
  expect(screen.getAllByText(/^One fix/)).toHaveLength(2)
  await expectNoAccessibilityViolations(container)
})

test('notes read as headings, lists and links, and never as markup', async () => {
  stubHost(() => Response.json(report({ releases: [release('0.5.0')] })))
  renderApp(<UpdatesPanel />)

  await userEvent.setup().click(await screen.findByRole('button', { name: /^What's new/ }))
  const shown = within(screen.getByRole('region', { name: 'Updates' }))
  expect(shown.getByRole('heading', { name: 'Added' })).toBeInTheDocument()
  expect(shown.getByRole('heading', { name: 'Fixed' })).toBeInTheDocument()
  const notesItems = shown.getAllByRole('listitem').filter((item) => item.closest('[lang="en"]'))
  expect(notesItems.map((item) => item.textContent)).toEqual([
    'Settings → Media holds ffprobe and wraps onto a second line.',
    expect.stringContaining('<img src=x onerror=alert(1)>'),
    'One fix for Dual Audio, 2 * 3.',
  ])
  expect(shown.getByText('Settings → Media').tagName).toBe('STRONG')
  expect(shown.getByText('Dual Audio').tagName).toBe('EM')
  expect(shown.getByText('Back up first.').tagName).toBe('P')
  expect(shown.getByText('ffprobe').tagName).toBe('CODE')
  // The script's label stays text.
  expect(shown.getByText(/See a script/)).toBeInTheDocument()
  expect(shown.queryByRole('link', { name: 'a script' })).not.toBeInTheDocument()
  expect(shown.getByRole('link', { name: 'the setup' })).toBeInTheDocument()
  expect(shown.queryByRole('img')).not.toBeInTheDocument()
})

test('an up-to-date development build says so', async () => {
  stubHost(() =>
    Response.json(
      report({
        current_version: '0.5.1.dev3+g1a2b3c4',
        development: true,
        releases: [release('0.5.0')],
        status: 'current',
      }),
    ),
  )
  renderApp(<UpdatesPanel />)

  expect(await screen.findByText('Up to date')).toBeInTheDocument()
  expect(screen.getByText('Development build')).toBeInTheDocument()
})

test('a build without a version is shown the latest and not called behind', async () => {
  stubHost(() =>
    Response.json(
      report({ current_version: '0.0.0', releases: [release('0.5.0')], status: 'unknown' }),
    ),
  )
  renderApp(<UpdatesPanel />)

  expect(await screen.findByText(/does not know its version/)).toBeInTheDocument()
  expect(screen.queryByText('Update available')).not.toBeInTheDocument()
  expect(screen.queryByText('Up to date')).not.toBeInTheDocument()
})

test('an unreachable GitHub leaves the version and the links', async () => {
  stubHost(() => Response.json(report({ ...off, failed: true, status: 'unknown' })))
  renderApp(<UpdatesPanel />)

  expect(await screen.findByText("Couldn't check for updates.")).toBeInTheDocument()
  expect(screen.getByText('Running 0.4.0')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Source code' })).toBeInTheDocument()
  expect(screen.queryByText(/does not know its version/)).not.toBeInTheDocument()
})

test('an administrator turns the check off and on; a refused save is said', async () => {
  let enabled = true
  let refuse = false
  stubHost(
    () => Response.json(enabled ? report() : report(off)),
    (next) => {
      if (refuse) return Response.json({ detail: 'the database is busy' }, { status: 503 })
      enabled = next
      return Response.json({ enabled })
    },
  )
  const user = userEvent.setup()
  renderApp(<UpdatesPanel />)

  const box = await screen.findByRole('checkbox', { name: 'Check GitHub for new releases' })
  expect(box).toBeChecked()
  await user.click(box)
  expect(await screen.findByText('Update checks are off.')).toBeInTheDocument()
  expect(box).not.toBeChecked()
  expect(screen.queryByRole('button', { name: /^What's new/ })).not.toBeInTheDocument()

  refuse = true
  await user.click(box)
  expect(await screen.findByRole('alert')).toHaveTextContent('the database is busy')
  await waitFor(() => expect(box).not.toBeChecked())
})

test('a saved choice stays shown when the read after it fails', async () => {
  let saved = false
  stubHost(
    () =>
      saved
        ? Response.json({ detail: 'the host is restarting' }, { status: 503 })
        : Response.json(report()),
    () => {
      saved = true
      return Response.json({ enabled: false })
    },
  )
  const user = userEvent.setup()
  renderApp(<UpdatesPanel />)

  const box = await screen.findByRole('checkbox', { name: 'Check GitHub for new releases' })
  await user.click(box)
  expect(await screen.findByText('the host is restarting')).toBeInTheDocument()
  expect(box).not.toBeChecked()
  expect(screen.queryByText('Update available')).not.toBeInTheDocument()
})

test('a viewer reads the result without the setting', async () => {
  stubHost(() => Response.json(report()))
  renderApp(<UpdatesPanel />, { session: sessionFor('viewer') })

  expect(await screen.findByText('Update available')).toBeInTheDocument()
  expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
})
