import { QueryClient } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp, sessionFor } from '../test/render'
import { QualitySizesPage } from './quality-sizes-page'

type Recorded = { body: unknown; method: string; path: string }

type Row = {
  configured: boolean
  definition: string
  kind: string
  maximum: number | null
  minimum: number
  preferred: number | null
  default_minimum: number
  default_maximum: number | null
  default_preferred: number | null
}

const definitions = [
  ['webdl-1080p', 'WEBDL-1080p'],
  ['sdtv', 'SDTV'],
  ['hdtv-1080p', 'HDTV-1080p'],
  ['dvd', 'DVD'],
  ['bluray-1080p', 'Bluray-1080p'],
].map(([id, name]) => ({ id, modifier: 'none', name, resolutions: [1080], source: 'webdl' }))

function size(
  kind: string,
  definition: string,
  [minimum, maximum, preferred]: readonly [number, number | null, number | null],
  [defaultMinimum, defaultMaximum, defaultPreferred]: readonly [
    number,
    number | null,
    number | null,
  ],
  configured: boolean,
): Row {
  return {
    configured,
    default_maximum: defaultMaximum,
    default_minimum: defaultMinimum,
    default_preferred: defaultPreferred,
    definition,
    kind,
    maximum,
    minimum,
    preferred,
  }
}

// The captured upstream defaults (Sonarr 4–130, 2–100, 4–125; Radarr 0–100
// and 0–no limit; preferred 95, none for Bluray-1080p). Movie WEBDL-1080p and
// Bluray-1080p were stored away from them; movie DVD was stored at its
// default, as a full Recyclarr sync does.
const sizes: readonly Row[] = [
  size('tv', 'webdl-1080p', [4, 130, 95], [4, 130, 95], false),
  size('tv', 'sdtv', [2, 100, 95], [2, 100, 95], false),
  size('tv', 'hdtv-1080p', [4, 125, 95], [4, 125, 95], false),
  size('movie', 'webdl-1080p', [10, null, 95], [0, 100, 95], true),
  size('movie', 'dvd', [0, 100, 95], [0, 100, 95], true),
  size('movie', 'bluray-1080p', [100, 1500, 400], [0, null, null], true),
]

type Change = {
  kind: string
  definition: string
  minimum: number
  maximum: number | null
  preferred: number | null
}

/** The host's PUT: the named rows stored over `table`, the whole table answered. */
function storedOver(table: readonly Row[], body: unknown): Row[] {
  const changes = body as readonly Change[]
  return table.map((row) => {
    const change = changes.find(
      (entry) => entry.kind === row.kind && entry.definition === row.definition,
    )
    return change === undefined ? row : { ...row, ...change, configured: true }
  })
}

type Host = {
  put?: (body: unknown, table: readonly Row[]) => Response | Promise<Response>
  remove?: () => Response | Promise<Response> | undefined
  /** What the next GET answers instead, for a refetch while edits are held. */
  table?: () => readonly Row[]
}

function stubHost({ put, remove, table }: Host = {}) {
  const requests: Recorded[] = []
  let current: readonly Row[] = sizes
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname
      const body = request.method === 'PUT' ? await request.clone().json() : null
      requests.push({ body, method: request.method, path })
      if (path === '/api/v1/quality-definitions') return Response.json(definitions)
      if (path === '/api/v1/quality-sizes' && request.method === 'GET') {
        if (table !== undefined) current = table()
        return Response.json(current)
      }
      if (path === '/api/v1/quality-sizes' && request.method === 'PUT') {
        if (put !== undefined) return put(body, current)
        current = storedOver(current, body)
        return Response.json(current)
      }
      if (path === '/api/v1/quality-sizes' && request.method === 'DELETE') {
        const refused = await remove?.()
        if (refused !== undefined) return refused
        current = current.map((row) => ({
          ...row,
          configured: false,
          maximum: row.default_maximum,
          minimum: row.default_minimum,
          preferred: row.default_preferred,
        }))
        return Response.json(current)
      }
      const reset = /^\/api\/v1\/quality-sizes\/([a-z]+)\/([a-z0-9-]+)$/.exec(path)
      if (request.method === 'DELETE' && reset !== null) {
        const refused = await remove?.()
        if (refused !== undefined) return refused
        current = current.map((row) =>
          row.kind === reset[1] && row.definition === reset[2]
            ? {
                ...row,
                configured: false,
                maximum: row.default_maximum,
                minimum: row.default_minimum,
                preferred: row.default_preferred,
              }
            : row,
        )
        return Response.json(current)
      }
      return Response.json({ detail: 'no route' }, { status: 404 })
    }),
  )
  return requests
}

const writes = (requests: readonly Recorded[]) => requests.filter((entry) => entry.method !== 'GET')

function row(list: HTMLElement, quality: string): HTMLElement {
  const found = within(list).getByText(quality, { selector: 'span' }).closest('li')
  if (found === null) throw new Error(`no row for ${quality}`)
  return found
}

const series = () => screen.findByTestId('quality-sizes-tv')
const movies = () => screen.findByTestId('quality-sizes-movie')
const slider = (
  item: HTMLElement,
  end: 'Minimum' | 'Preferred size' | 'Maximum',
  quality: string,
) => within(item).getByRole('slider', { name: `${end} for ${quality}` })

async function openMenu(
  user: ReturnType<typeof userEvent.setup>,
  item: HTMLElement,
  quality: string,
) {
  await user.click(within(item).getByRole('button', { name: `More actions for ${quality}` }))
  return screen.findByRole('menu')
}

afterEach(() => vi.unstubAllGlobals())

test('a slider moved by keyboard updates its readout and is held until Save changes', async () => {
  const requests = stubHost()
  const user = userEvent.setup()
  const { container } = renderApp(<QualitySizesPage />)

  const webdl = row(await series(), 'WEBDL-1080p')
  for (const text of ['4 MB/min', '≈ 0.23 GB/h', '130 MB/min', '≈ 7.6 GB/h'])
    expect(within(webdl).getByText(text)).toBeInTheDocument()
  expect(within(webdl).queryByText('Changed')).not.toBeInTheDocument()
  const minimum = slider(webdl, 'Minimum', 'WEBDL-1080p')
  const maximum = slider(webdl, 'Maximum', 'WEBDL-1080p')
  expect(minimum).toHaveAttribute('aria-valuetext', '4 MB/min, about 0.23 GB per hour')
  // Stored at the default is not changed; stored away from it is.
  expect(within(row(await movies(), 'DVD')).queryByText('Changed')).not.toBeInTheDocument()
  expect(within(row(await movies(), 'WEBDL-1080p')).getByText('Changed')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)

  // Square-root track: 4 MB/min sits at 13 of 200; one step up is 14²/40.
  minimum.focus()
  await user.keyboard('{ArrowRight}')
  expect(within(webdl).getByText('4.9 MB/min')).toBeInTheDocument()
  expect(within(webdl).getByText('≈ 0.29 GB/h')).toBeInTheDocument()
  expect(minimum).toHaveAttribute('aria-valuetext', '4.9 MB/min, about 0.29 GB per hour')
  // A held edit is the save bar's to show, not the row's.
  expect(within(webdl).queryByText('Changed')).not.toBeInTheDocument()

  // The top of the track is no limit.
  maximum.focus()
  await user.keyboard('{End}')
  expect(within(webdl).getByText('No limit')).toBeInTheDocument()
  expect(maximum).toHaveAttribute('aria-valuetext', 'No limit')
  await user.keyboard('{PageDown}')
  // A page is a tenth of the track: 180²/40.
  expect(within(webdl).getByText('810 MB/min')).toBeInTheDocument()

  const sdtv = row(await series(), 'SDTV')
  slider(sdtv, 'Minimum', 'SDTV').focus()
  await user.keyboard('{Home}')
  expect(within(sdtv).getByText('No minimum')).toBeInTheDocument()

  expect(screen.getByText('2 unsaved changes')).toBeInTheDocument()
  expect(writes(requests)).toHaveLength(0)
  await expectNoAccessibilityViolations(container)

  await user.click(screen.getByRole('button', { name: 'Save changes' }))

  await waitFor(() => expect(writes(requests)).toHaveLength(1))
  expect(writes(requests)[0]).toEqual({
    body: [
      { definition: 'webdl-1080p', kind: 'tv', maximum: 810, minimum: 4.9, preferred: 95 },
      { definition: 'sdtv', kind: 'tv', maximum: 100, minimum: 0, preferred: 95 },
    ],
    method: 'PUT',
    path: '/api/v1/quality-sizes',
  })
  await waitFor(() =>
    expect(screen.queryByRole('button', { name: 'Save changes' })).not.toBeInTheDocument(),
  )
  // The host's answer is what the rows now show: stored away from the default.
  expect(within(webdl).getByText('810 MB/min')).toBeInTheDocument()
  expect(within(webdl).getByText('Changed')).toBeInTheDocument()
  expect(within(sdtv).getByText('Changed')).toBeInTheDocument()
})

test('a thumb moved back, or discarded edits, leave nothing to save', async () => {
  const requests = stubHost()
  const user = userEvent.setup()
  renderApp(<QualitySizesPage />)

  const webdl = row(await series(), 'WEBDL-1080p')
  slider(webdl, 'Maximum', 'WEBDL-1080p').focus()
  await user.keyboard('{ArrowLeft}')
  expect(within(webdl).getByText('126 MB/min')).toBeInTheDocument()
  expect(screen.getByText('1 unsaved change')).toBeInTheDocument()
  // Back to where the stored 130 sits: the exact value, not the track's 129.6.
  await user.keyboard('{ArrowRight}')
  expect(within(webdl).getByText('130 MB/min')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Save changes' })).not.toBeInTheDocument()

  await user.keyboard('{ArrowLeft}{ArrowLeft}')
  expect(screen.getByText('1 unsaved change')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Discard changes' }))
  expect(within(webdl).getByText('130 MB/min')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Save changes' })).not.toBeInTheDocument()
  expect(writes(requests)).toHaveLength(0)
})

test('an end moved onto the preference pushes it, and the ends stop at each other', async () => {
  const requests = stubHost()
  const user = userEvent.setup()
  renderApp(<QualitySizesPage />)

  // 4–125, preferring 95: the minimum carries the preference with it and
  // stops at the maximum, whose track position stands for 126 (71²/40), so it
  // takes the maximum's exact size.
  const hdtv = row(await series(), 'HDTV-1080p')
  slider(hdtv, 'Minimum', 'HDTV-1080p').focus()
  await user.keyboard('{End}')
  expect(within(hdtv).getAllByText('125 MB/min')).toHaveLength(2)
  expect(within(hdtv).getByText('Preferred 125 MB/min')).toBeInTheDocument()

  // 100–1500 preferring 400: the maximum carries the preference down to the
  // minimum (99.2 on the track, 63²/40) and stops there.
  const bluray = row(await movies(), 'Bluray-1080p')
  slider(bluray, 'Maximum', 'Bluray-1080p').focus()
  await user.keyboard('{Home}')
  expect(within(bluray).getAllByText('100 MB/min')).toHaveLength(2)
  expect(within(bluray).getByText('Preferred 100 MB/min')).toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'Save changes' }))
  await waitFor(() => expect(writes(requests)).toHaveLength(1))
  expect(writes(requests)[0]?.body).toEqual([
    { definition: 'hdtv-1080p', kind: 'tv', maximum: 125, minimum: 125, preferred: 125 },
    { definition: 'bluray-1080p', kind: 'movie', maximum: 100, minimum: 100, preferred: 100 },
  ])
})

test('a maximum under "Prefer largest" is lowered directly and keeps the preference', async () => {
  const requests = stubHost()
  const user = userEvent.setup()
  renderApp(<QualitySizesPage />)

  // No maximum: the preference moved to the top sits on the maximum.
  const movie = row(await movies(), 'WEBDL-1080p')
  slider(movie, 'Preferred size', 'WEBDL-1080p').focus()
  await user.keyboard('{End}')
  expect(within(movie).getByText('Prefer largest')).toBeInTheDocument()

  // One step down from the top is 990 (199²/40); the ring rides along.
  const maximum = slider(movie, 'Maximum', 'WEBDL-1080p')
  maximum.focus()
  await user.keyboard('{ArrowLeft}')
  expect(within(movie).getByText('990 MB/min')).toBeInTheDocument()
  expect(within(movie).getByText('Prefer largest')).toBeInTheDocument()
  expect(slider(movie, 'Preferred size', 'WEBDL-1080p')).toHaveValue('199')

  await user.click(screen.getByRole('button', { name: 'Save changes' }))
  await waitFor(() => expect(writes(requests)).toHaveLength(1))
  expect(writes(requests)[0]?.body).toEqual([
    { definition: 'webdl-1080p', kind: 'movie', maximum: 990, minimum: 10, preferred: null },
  ])
})

test('the preferred thumb at the top prefers the largest, and back takes the stored size', async () => {
  const requests = stubHost()
  const user = userEvent.setup()
  renderApp(<QualitySizesPage />)

  // No maximum, so the preference can reach the top of the track.
  const movie = row(await movies(), 'WEBDL-1080p')
  const preferred = slider(movie, 'Preferred size', 'WEBDL-1080p')
  expect(within(movie).getByText('Preferred 95 MB/min')).toBeInTheDocument()
  preferred.focus()
  await user.keyboard('{End}')
  expect(within(movie).getByText('Prefer largest')).toBeInTheDocument()
  expect(preferred).toHaveAttribute('aria-valuetext', 'Prefer largest')
  // Moved back to where the stored 95 sits: exact again, nothing to save.
  // Home stops at the minimum (10 MB/min, position 20); 42 steps on is 95's.
  await user.keyboard('{Home}')
  expect(within(movie).getByText('Preferred 10 MB/min')).toBeInTheDocument()
  for (let step = 0; step < 42; step += 1) await user.keyboard('{ArrowRight}')
  expect(within(movie).getByText('Preferred 95 MB/min')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Save changes' })).not.toBeInTheDocument()

  await user.keyboard('{End}')
  await user.click(screen.getByRole('button', { name: 'Save changes' }))
  await waitFor(() => expect(writes(requests)).toHaveLength(1))
  expect(writes(requests)[0]?.body).toEqual([
    { definition: 'webdl-1080p', kind: 'movie', maximum: null, minimum: 10, preferred: null },
  ])
})

test('a stored maximum above the track survives a minimum move and the top is no limit', async () => {
  const requests = stubHost()
  const user = userEvent.setup()
  renderApp(<QualitySizesPage />)

  const bluray = row(await movies(), 'Bluray-1080p')
  slider(bluray, 'Minimum', 'Bluray-1080p').focus()
  await user.keyboard('{ArrowRight}')
  expect(within(bluray).getByText('1,500 MB/min')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Save changes' }))
  await waitFor(() => expect(writes(requests)).toHaveLength(1))
  expect(writes(requests)[0]?.body).toEqual([
    { definition: 'bluray-1080p', kind: 'movie', maximum: 1500, minimum: 102, preferred: 400 },
  ])
  await waitFor(() =>
    expect(screen.queryByRole('button', { name: 'Save changes' })).not.toBeInTheDocument(),
  )

  // The maximum already sits at the top; moved away and back, it is no limit.
  const maximum = slider(bluray, 'Maximum', 'Bluray-1080p')
  maximum.focus()
  await user.keyboard('{ArrowLeft}')
  expect(within(bluray).getByText('990 MB/min')).toBeInTheDocument()
  await user.keyboard('{End}')
  expect(within(bluray).getByText('No limit')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Save changes' }))
  await waitFor(() => expect(writes(requests)).toHaveLength(2))
  expect(writes(requests)[1]?.body).toEqual([
    { definition: 'bluray-1080p', kind: 'movie', maximum: null, minimum: 102, preferred: 400 },
  ])
})

test('nothing moves while a save is out, and its answer clears what it sent', async () => {
  let answer: (response: Response) => void = () => undefined
  const requests = stubHost({
    put: (body, table) =>
      new Promise((resolve) => {
        answer = () => resolve(Response.json(storedOver(table, body)))
      }),
  })
  const user = userEvent.setup()
  renderApp(<QualitySizesPage />)

  const webdl = row(await series(), 'WEBDL-1080p')
  slider(webdl, 'Maximum', 'WEBDL-1080p').focus()
  await user.keyboard('{ArrowLeft}')
  await user.click(screen.getByRole('button', { name: 'Save changes' }))
  await waitFor(() => expect(writes(requests)).toHaveLength(1))

  expect(slider(webdl, 'Maximum', 'WEBDL-1080p')).toBeDisabled()
  expect(slider(row(await series(), 'SDTV'), 'Minimum', 'SDTV')).toBeDisabled()
  // Pending, not disabled: Save keeps focus and refuses a second press.
  const saving = screen.getByRole('button', { name: 'Save changes' })
  expect(saving).toHaveAttribute('aria-disabled', 'true')
  expect(saving).toHaveFocus()
  await user.click(saving)
  expect(writes(requests)).toHaveLength(1)
  await user.click(within(webdl).getByRole('button', { name: 'More actions for WEBDL-1080p' }))
  for (const item of await screen.findAllByRole('menuitem'))
    expect(item).toHaveAttribute('aria-disabled', 'true')
  await user.keyboard('{Escape}')

  answer(Response.json([]))
  await waitFor(() =>
    expect(screen.queryByRole('button', { name: 'Save changes' })).not.toBeInTheDocument(),
  )
  expect(within(webdl).getByText('126 MB/min')).toBeInTheDocument()
  expect(slider(webdl, 'Maximum', 'WEBDL-1080p')).toBeEnabled()
  expect(writes(requests)).toHaveLength(1)
})

test('a refetch while edits are held keeps them, dropping one the host now answers', async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  let table: readonly Row[] = sizes
  const requests = stubHost({ table: () => table })
  const user = userEvent.setup()
  renderApp(<QualitySizesPage />, { queryClient: client })

  const webdl = row(await series(), 'WEBDL-1080p')
  slider(webdl, 'Maximum', 'WEBDL-1080p').focus()
  await user.keyboard('{ArrowLeft}')
  const sdtv = row(await series(), 'SDTV')
  slider(sdtv, 'Minimum', 'SDTV').focus()
  await user.keyboard('{Home}')
  expect(screen.getByText('2 unsaved changes')).toBeInTheDocument()

  // Another client stores SDTV at exactly the held range.
  table = sizes.map((entry) =>
    entry.kind === 'tv' && entry.definition === 'sdtv'
      ? { ...entry, configured: true, minimum: 0 }
      : entry,
  )
  await client.invalidateQueries({ queryKey: ['quality-sizes'] })

  expect(await screen.findByText('1 unsaved change')).toBeInTheDocument()
  expect(within(webdl).getByText('126 MB/min')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Save changes' }))
  await waitFor(() => expect(writes(requests)).toHaveLength(1))
  expect(writes(requests)[0]?.body).toEqual([
    { definition: 'webdl-1080p', kind: 'tv', maximum: 126, minimum: 4, preferred: 95 },
  ])
})

test('Reset to default asks first, forgets the stored row and leaves other edits held', async () => {
  const requests = stubHost()
  const user = userEvent.setup()
  const { container } = renderApp(<QualitySizesPage />)

  // A row at its default offers the reset, disabled, and says why.
  const sdtv = row(await series(), 'SDTV')
  const atDefault = within(await openMenu(user, sdtv, 'SDTV')).getByRole('menuitem', {
    name: 'Reset to default',
  })
  expect(atDefault).toHaveAttribute('aria-disabled', 'true')
  expect(atDefault).toHaveAccessibleDescription('Already the default')
  await expectNoAccessibilityViolations(container)
  await user.keyboard('{Escape}')

  // Held but not stored: the reset drops the held edit and writes nothing.
  slider(sdtv, 'Minimum', 'SDTV').focus()
  await user.keyboard('{Home}')
  await user.click(
    within(await openMenu(user, sdtv, 'SDTV')).getByRole('menuitem', { name: 'Reset to default' }),
  )
  expect(within(sdtv).getByText('2 MB/min')).toBeInTheDocument()
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  expect(writes(requests)).toHaveLength(0)

  // Another row's edit stays held through a reset.
  const webdl = row(await series(), 'WEBDL-1080p')
  slider(webdl, 'Maximum', 'WEBDL-1080p').focus()
  await user.keyboard('{ArrowLeft}')

  // Stored at the default: not changed, but still a row to forget.
  const dvd = row(await movies(), 'DVD')
  const dvdReset = within(await openMenu(user, dvd, 'DVD')).getByRole('menuitem', {
    name: 'Reset to default',
  })
  expect(dvdReset).not.toHaveAttribute('aria-disabled')
  await user.keyboard('{Escape}')

  const movie = row(await movies(), 'WEBDL-1080p')
  expect(within(movie).getByText('10 MB/min')).toBeInTheDocument()
  expect(within(movie).getByText('Changed')).toBeInTheDocument()
  await user.click(
    within(await openMenu(user, movie, 'WEBDL-1080p')).getByRole('menuitem', {
      name: 'Reset to default',
    }),
  )
  const confirm = await screen.findByRole('dialog', {
    name: 'Reset WEBDL-1080p to up to 100 MB/min?',
  })
  await expectNoAccessibilityViolations(container)
  expect(writes(requests)).toHaveLength(0)
  // Forgetting what a person set reads in the critical tone, not the accent.
  const confirmReset = within(confirm).getByRole('button', { name: 'Reset to default' })
  expect(confirmReset).toHaveClass('bg-status-critical')
  expect(confirmReset).not.toHaveClass('bg-accent')
  await user.click(confirmReset)

  await waitFor(() => expect(writes(requests)).toHaveLength(1))
  expect(writes(requests)[0]).toEqual({
    body: null,
    method: 'DELETE',
    path: '/api/v1/quality-sizes/movie/webdl-1080p',
  })
  expect(await within(movie).findByText('100 MB/min')).toBeInTheDocument()
  expect(within(movie).getByText('No minimum')).toBeInTheDocument()
  expect(within(movie).queryByText('Changed')).not.toBeInTheDocument()
  expect(within(webdl).getByText('126 MB/min')).toBeInTheDocument()
  expect(screen.getByText('1 unsaved change')).toBeInTheDocument()
})

test('a reset blocks saving while it is out, and a refused one keeps the held edit', async () => {
  let refuse: () => void = () => undefined
  const requests = stubHost({
    remove: () =>
      new Promise((resolve) => {
        refuse = () => resolve(Response.json({ detail: 'database is locked' }, { status: 500 }))
      }),
  })
  const user = userEvent.setup()
  renderApp(<QualitySizesPage />)

  const movie = row(await movies(), 'WEBDL-1080p')
  slider(movie, 'Minimum', 'WEBDL-1080p').focus()
  await user.keyboard('{ArrowLeft}')
  expect(within(movie).getByText('9.03 MB/min')).toBeInTheDocument()
  await user.click(
    within(await openMenu(user, movie, 'WEBDL-1080p')).getByRole('menuitem', {
      name: 'Reset to default',
    }),
  )
  const confirm = await screen.findByRole('dialog')
  await user.click(within(confirm).getByRole('button', { name: 'Reset to default' }))
  await waitFor(() => expect(writes(requests)).toHaveLength(1))
  expect(screen.getByRole('button', { name: 'Save changes' })).toBeDisabled()
  expect(slider(movie, 'Minimum', 'WEBDL-1080p')).toBeDisabled()

  refuse()
  expect(await screen.findByText('The limit was not reset: WEBDL-1080p')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Save changes' })).toBeEnabled()
  expect(writes(requests)).toHaveLength(1)
  expect(within(movie).getByText('9.03 MB/min')).toBeInTheDocument()
  expect(screen.getByText('1 unsaved change')).toBeInTheDocument()
})

test('exact values are held with the slider edits, and a host refusal keeps them', async () => {
  const requests = stubHost({
    put: () => Response.json({ detail: 'database is locked' }, { status: 500 }),
  })
  const user = userEvent.setup()
  const { container } = renderApp(<QualitySizesPage />)

  const movie = row(await movies(), 'WEBDL-1080p')
  await user.click(
    within(await openMenu(user, movie, 'WEBDL-1080p')).getByRole('menuitem', {
      name: 'Enter exact values…',
    }),
  )
  const dialog = await screen.findByRole('dialog', { name: 'Movies: WEBDL-1080p' })
  const minimum = within(dialog).getByRole('textbox', { name: 'Minimum (MB/min)' })
  const maximum = within(dialog).getByRole('textbox', { name: 'Maximum (MB/min)' })
  expect(minimum).toHaveValue('10')
  expect(maximum).toHaveValue('')

  await user.clear(minimum)
  await user.type(minimum, '25')
  await user.type(maximum, '4')
  expect(within(dialog).getByText('The maximum must not be below the minimum.')).toBeInTheDocument()
  expect(within(dialog).getByRole('button', { name: 'Apply' })).toBeDisabled()
  await user.clear(minimum)
  await user.type(minimum, '-1')
  expect(within(dialog).getByText('Enter a number of 0 or more.')).toBeInTheDocument()
  // A leading separator and a decimal comma are both numbers.
  await user.clear(minimum)
  await user.type(minimum, '.5')
  expect(within(dialog).queryByText('Enter a number of 0 or more.')).not.toBeInTheDocument()
  await user.clear(minimum)
  await user.type(minimum, '2,5')
  await user.clear(maximum)
  await user.type(maximum, '1234.5')
  const preferred = within(dialog).getByRole('textbox', { name: 'Preferred (MB/min)' })
  expect(preferred).toHaveValue('95')
  await user.clear(preferred)
  await user.type(preferred, '2000')
  expect(
    within(dialog).getByText('The preferred size must lie between the minimum and the maximum.'),
  ).toBeInTheDocument()
  expect(within(dialog).getByRole('button', { name: 'Apply' })).toBeDisabled()
  await user.clear(preferred)
  await user.type(preferred, '50')
  await expectNoAccessibilityViolations(container)
  await user.click(within(dialog).getByRole('button', { name: 'Apply' }))

  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  // Above the track's top, the exact value still reads as itself.
  expect(within(movie).getByText('2.5 MB/min')).toBeInTheDocument()
  expect(within(movie).getByText('1,234.5 MB/min')).toBeInTheDocument()
  expect(writes(requests)).toHaveLength(0)

  await user.click(screen.getByRole('button', { name: 'Save changes' }))
  expect(await screen.findByText('The changes were not saved')).toBeInTheDocument()
  expect(writes(requests)).toEqual([
    {
      body: [
        {
          definition: 'webdl-1080p',
          kind: 'movie',
          maximum: 1234.5,
          minimum: 2.5,
          preferred: 50,
        },
      ],
      method: 'PUT',
      path: '/api/v1/quality-sizes',
    },
  ])
  expect(within(movie).getByText('1,234.5 MB/min')).toBeInTheDocument()
  expect(screen.getByText('1 unsaved change')).toBeInTheDocument()
})

test('a stored preference above the maximum is brought into the range by an edit', async () => {
  // A compat client may store 95 beside a 50 maximum; the host refuses that
  // from a native write, so any edit of the row sends a preference it accepts.
  const requests = stubHost({
    table: () =>
      sizes.map((entry) =>
        entry.kind === 'tv' && entry.definition === 'sdtv'
          ? { ...entry, configured: true, maximum: 50, minimum: 5 }
          : entry,
      ),
  })
  const user = userEvent.setup()
  renderApp(<QualitySizesPage />)

  const sdtv = row(await series(), 'SDTV')
  slider(sdtv, 'Minimum', 'SDTV').focus()
  await user.keyboard('{ArrowRight}')
  await user.click(screen.getByRole('button', { name: 'Save changes' }))
  await waitFor(() => expect(writes(requests)).toHaveLength(1))
  expect(writes(requests)[0]?.body).toEqual([
    { definition: 'sdtv', kind: 'tv', maximum: 50, minimum: 5.63, preferred: 50 },
  ])
})

test('a role that cannot manage settings reads the limits without editing them', async () => {
  stubHost()
  renderApp(<QualitySizesPage />, { session: sessionFor('viewer') })

  const webdl = row(await series(), 'WEBDL-1080p')
  expect(slider(webdl, 'Minimum', 'WEBDL-1080p')).toBeDisabled()
  expect(within(webdl).queryByRole('button', { name: /More actions/ })).not.toBeInTheDocument()
})

test('Reset all asks first, forgets every stored row in one write and drops held edits', async () => {
  const requests = stubHost()
  const user = userEvent.setup()
  const { container } = renderApp(<QualitySizesPage />)

  const webdl = row(await series(), 'WEBDL-1080p')
  slider(webdl, 'Maximum', 'WEBDL-1080p').focus()
  await user.keyboard('{ArrowLeft}')
  expect(screen.getByText('1 unsaved change')).toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'Reset all to defaults' }))
  const confirm = await screen.findByRole('dialog', {
    name: 'Reset every quality size to its default?',
  })
  await expectNoAccessibilityViolations(container)
  expect(writes(requests)).toHaveLength(0)
  const confirmAll = within(confirm).getByRole('button', { name: 'Reset all to defaults' })
  expect(confirmAll).toHaveClass('bg-status-critical')
  // Opened on Cancel: Enter straight away forgets nothing.
  expect(within(confirm).getByRole('button', { name: 'Cancel' })).toHaveFocus()
  await user.click(confirmAll)

  await waitFor(() => expect(writes(requests)).toHaveLength(1))
  expect(writes(requests)[0]).toEqual({
    body: null,
    method: 'DELETE',
    path: '/api/v1/quality-sizes',
  })
  const movie = row(await movies(), 'WEBDL-1080p')
  expect(await within(movie).findByText('100 MB/min')).toBeInTheDocument()
  expect(within(movie).queryByText('Changed')).not.toBeInTheDocument()
  // The reset covers the preference too: Bluray-1080p's default has none.
  const bluray = row(await movies(), 'Bluray-1080p')
  expect(within(bluray).getByText('No limit')).toBeInTheDocument()
  expect(within(bluray).getByText('Prefer largest')).toBeInTheDocument()
  expect(within(webdl).getByText('130 MB/min')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Save changes' })).not.toBeInTheDocument()
  // Nothing is stored now, so there is nothing left to reset.
  // Disabled while it holds focus, it keeps it.
  expect(screen.getByRole('button', { name: 'Reset all to defaults' })).toHaveFocus()
  expect(screen.getByRole('button', { name: 'Reset all to defaults' })).toHaveAttribute(
    'aria-disabled',
    'true',
  )
  // Held, it asks nothing again; once focus leaves, it is really disabled.
  await user.keyboard('{Enter}')
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(writes(requests)).toHaveLength(1)
  await user.tab()
  expect(screen.getByRole('button', { name: 'Reset all to defaults' })).toBeDisabled()
})

test('Reset all is disabled with nothing stored, and a refused one keeps held edits', async () => {
  let refuse = false
  const requests = stubHost({
    remove: () =>
      refuse ? Response.json({ detail: 'database is locked' }, { status: 500 }) : undefined,
    table: () => (refuse ? sizes : sizes.map((entry) => ({ ...entry, configured: false }))),
  })
  const user = userEvent.setup()
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  renderApp(<QualitySizesPage />, { queryClient: client })

  await series()
  expect(screen.getByRole('button', { name: 'Reset all to defaults' })).toBeDisabled()

  refuse = true
  await client.invalidateQueries({ queryKey: ['quality-sizes'] })
  await waitFor(() =>
    expect(screen.getByRole('button', { name: 'Reset all to defaults' })).toBeEnabled(),
  )
  const webdl = row(await series(), 'WEBDL-1080p')
  slider(webdl, 'Maximum', 'WEBDL-1080p').focus()
  await user.keyboard('{ArrowLeft}')
  await user.click(screen.getByRole('button', { name: 'Reset all to defaults' }))
  const confirm = await screen.findByRole('dialog')
  await user.click(within(confirm).getByRole('button', { name: 'Reset all to defaults' }))

  expect(await screen.findByText('The limits were not reset')).toBeInTheDocument()
  expect(writes(requests)).toHaveLength(1)
  expect(within(webdl).getByText('126 MB/min')).toBeInTheDocument()
  expect(screen.getByText('1 unsaved change')).toBeInTheDocument()
})

test('leaving with held edits asks first, and staying keeps them', async () => {
  stubHost()
  const user = userEvent.setup()
  const { container } = renderApp(
    <>
      <QualitySizesPage />
      <Link to="/system">System</Link>
      <Link to="/settings">Settings</Link>
    </>,
    { initialPath: '/settings', pages: { '/system': () => <p>System page</p> } },
  )
  const away = () => screen.getByRole('link', { name: 'System' })

  // Nothing held: leaving does not ask.
  const webdl = row(await series(), 'WEBDL-1080p')
  await user.click(away())
  expect(await screen.findByText('System page')).toBeInTheDocument()
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  await user.click(screen.getByRole('link', { name: 'Settings' }))
  await waitFor(() => expect(screen.queryByText('System page')).not.toBeInTheDocument())

  slider(webdl, 'Maximum', 'WEBDL-1080p').focus()
  await user.keyboard('{ArrowLeft}')
  await user.click(away())
  const asked = await screen.findByRole('dialog', { name: 'Leave without saving 1 change?' })
  await expectNoAccessibilityViolations(container)
  expect(screen.queryByText('System page')).not.toBeInTheDocument()
  expect(within(asked).getByRole('button', { name: 'Leave without saving' })).toHaveClass(
    'bg-status-critical',
  )
  // The safe choice has focus; Escape stays too.
  expect(within(asked).getByRole('button', { name: 'Stay on this page' })).toHaveFocus()
  await user.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(screen.queryByText('System page')).not.toBeInTheDocument()
  await user.click(away())
  await user.click(
    within(await screen.findByRole('dialog')).getByRole('button', { name: 'Stay on this page' }),
  )
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(screen.queryByText('System page')).not.toBeInTheDocument()
  expect(within(webdl).getByText('126 MB/min')).toBeInTheDocument()
  expect(screen.getByText('1 unsaved change')).toBeInTheDocument()

  await user.click(away())
  await user.click(
    within(await screen.findByRole('dialog')).getByRole('button', {
      name: 'Leave without saving',
    }),
  )
  expect(await screen.findByText('System page')).toBeInTheDocument()
})

test('leaving while a save is out says it waits for the save, and Stay calls the leave off', async () => {
  let answer: (response: Response) => void = () => undefined
  const requests = stubHost({
    put: (body, table) =>
      new Promise((resolve) => {
        answer = (response) =>
          resolve(response.ok ? Response.json(storedOver(table, body)) : response)
      }),
  })
  const user = userEvent.setup()
  renderApp(
    <>
      <QualitySizesPage />
      <Link to="/system">System</Link>
      <Link to="/settings">Settings</Link>
    </>,
    { initialPath: '/settings', pages: { '/system': () => <p>System page</p> } },
  )
  const away = () => screen.getByRole('link', { name: 'System' })
  const saveHeld = async () => {
    slider(row(await series(), 'WEBDL-1080p'), 'Maximum', 'WEBDL-1080p').focus()
    await user.keyboard('{ArrowLeft}')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))
  }

  // The wait says so, and a save that lands lets the leave through.
  await saveHeld()
  await waitFor(() => expect(writes(requests)).toHaveLength(1))
  await user.click(away())
  const waiting = await screen.findByRole('dialog', { name: 'Saving your changes' })
  await expectNoAccessibilityViolations(waiting)
  expect(within(waiting).getByRole('button', { name: 'Stay on this page' })).toHaveFocus()
  expect(within(waiting).queryByRole('button', { name: 'Leave without saving' })).toBeNull()
  expect(screen.queryByText('System page')).not.toBeInTheDocument()
  answer(Response.json([]))
  expect(await screen.findByText('System page')).toBeInTheDocument()
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()

  // Stay calls the leave off; the save still lands, on this page.
  await user.click(screen.getByRole('link', { name: 'Settings' }))
  await saveHeld()
  await waitFor(() => expect(writes(requests)).toHaveLength(2))
  await user.click(away())
  await user.click(
    within(await screen.findByRole('dialog', { name: 'Saving your changes' })).getByRole('button', {
      name: 'Stay on this page',
    }),
  )
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  answer(Response.json([]))
  await waitFor(() =>
    expect(screen.queryByRole('button', { name: 'Save changes' })).not.toBeInTheDocument(),
  )
  expect(screen.queryByText('System page')).not.toBeInTheDocument()

  // A save that fails asks, as any leave with unsaved edits does.
  await saveHeld()
  await waitFor(() => expect(writes(requests)).toHaveLength(3))
  await user.click(away())
  await screen.findByRole('dialog', { name: 'Saving your changes' })
  answer(Response.json({ detail: 'database is locked' }, { status: 500 }))
  const asked = await screen.findByRole('dialog', { name: 'Leave without saving 1 change?' })
  await waitFor(() =>
    expect(within(asked).getByRole('button', { name: 'Stay on this page' })).toHaveFocus(),
  )
  expect(screen.queryByText('System page')).not.toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Stay on this page' }))
  expect(await screen.findByText('The changes were not saved')).toBeInTheDocument()
  expect(screen.getByText('1 unsaved change')).toBeInTheDocument()
})

test('a leave asked about goes through once a refetch shows nothing is left unsaved', async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  let table: readonly Row[] = sizes
  stubHost({ table: () => table })
  const user = userEvent.setup()
  renderApp(
    <>
      <QualitySizesPage />
      <Link to="/system">System</Link>
    </>,
    {
      initialPath: '/settings',
      pages: { '/system': () => <p>System page</p> },
      queryClient: client,
    },
  )

  slider(row(await series(), 'SDTV'), 'Minimum', 'SDTV').focus()
  await user.keyboard('{Home}')
  await user.click(screen.getByRole('link', { name: 'System' }))
  await screen.findByRole('dialog', { name: 'Leave without saving 1 change?' })

  // Another client stores SDTV at exactly the held range: nothing would be
  // lost, and the person asked to leave.
  table = sizes.map((entry) =>
    entry.kind === 'tv' && entry.definition === 'sdtv'
      ? { ...entry, configured: true, minimum: 0 }
      : entry,
  )
  await client.invalidateQueries({ queryKey: ['quality-sizes'] })

  expect(await screen.findByText('System page')).toBeInTheDocument()
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
})
