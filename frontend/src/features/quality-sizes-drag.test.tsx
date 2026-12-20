import { act, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { RangeSliderProps } from '../ui'
import { renderApp } from '../test/render'
import { QualitySizesPage } from './quality-sizes-page'

/**
 * Each quality's slider, counted by its label, with the handlers its row gave
 * it on the latest render. A drag is a run of `onChange` calls with no
 * `onChangeEnd` until the pointer lets go; calling the row's own handlers
 * drives exactly that without simulating pointer geometry jsdom does not have.
 */
const sliders = vi.hoisted(() => ({
  latest: new Map<string, RangeSliderProps>(),
  renders: new Map<string, number>(),
}))

vi.mock('../ui', async (original) => {
  const actual = await original<typeof import('../ui')>()
  return {
    ...actual,
    RangeSlider: (props: RangeSliderProps) => {
      sliders.renders.set(props.label, (sliders.renders.get(props.label) ?? 0) + 1)
      sliders.latest.set(props.label, props)
      return <actual.RangeSlider {...props} />
    },
  }
})

const sizes = (
  [
    ['webdl-1080p', 4, 130],
    ['sdtv', 2, 100],
    ['hdtv-1080p', 4, 125],
  ] as const
).map(([definition, minimum, maximum]) => ({
  configured: false,
  default_maximum: maximum,
  default_minimum: minimum,
  default_preferred: 95,
  definition,
  kind: 'tv',
  maximum,
  minimum,
  preferred: 95,
}))

afterEach(() => vi.unstubAllGlobals())

test('dragging one quality re-renders only its row', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname
      if (path === '/api/v1/quality-sizes') return Response.json(sizes)
      if (path === '/api/v1/quality-definitions') return Response.json([])
      return Response.json({ detail: 'no route' }, { status: 404 })
    }),
  )
  renderApp(<QualitySizesPage />)
  const list = await screen.findByTestId('quality-sizes-tv')
  expect(within(list).getAllByRole('listitem')).toHaveLength(3)

  const before = new Map(sliders.renders)
  // Ten pointer moves of the maximum thumb, still held down.
  for (let position = 80; position > 70; position -= 1)
    act(() => sliders.latest.get('webdl-1080p')?.onChange([13, 62, position]))

  expect(within(list).getByText('126 MB/min')).toBeInTheDocument()
  expect(sliders.renders.get('webdl-1080p')).toBe((before.get('webdl-1080p') ?? 0) + 10)
  for (const other of ['sdtv', 'hdtv-1080p'])
    expect(sliders.renders.get(other), other).toBe(before.get(other))

  // Letting go hands the range to the page, which may then render every row once.
  act(() => sliders.latest.get('webdl-1080p')?.onChangeEnd?.([13, 62, 71]))
  expect(screen.getByText('1 unsaved change')).toBeInTheDocument()
})

test('a preference waiting at the maximum follows a dragged maximum without changing', async () => {
  // "Prefer the largest" under a limit: the ring is drawn at the maximum.
  const rows = sizes.map((entry) =>
    entry.definition === 'sdtv' ? { ...entry, preferred: null } : entry,
  )
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname
      if (path === '/api/v1/quality-sizes') return Response.json(rows)
      if (path === '/api/v1/quality-definitions') return Response.json([])
      return Response.json({ detail: 'no route' }, { status: 404 })
    }),
  )
  renderApp(<QualitySizesPage />)
  const list = await screen.findByTestId('quality-sizes-tv')
  const sdtv = within(list).getByText('sdtv', { selector: 'span' }).closest('li')
  if (sdtv === null) throw new Error('no sdtv row')

  // Each move reports the thumbs as last drawn, the ring riding on the maximum.
  for (const high of [66, 68, 70]) {
    const [low = 0, middle = 0] = sliders.latest.get('sdtv')?.value ?? []
    act(() => sliders.latest.get('sdtv')?.onChange([low, middle, high]))
    expect(sliders.latest.get('sdtv')?.value[1]).toBe(high)
  }
  const rested = [...(sliders.latest.get('sdtv')?.value ?? [])]
  act(() => sliders.latest.get('sdtv')?.onChangeEnd?.(rested))

  // Position 70 (≈ 122 MB/min): the maximum went where it was dragged, the preference stayed none.
  expect(within(sdtv).getByText('122 MB/min')).toBeInTheDocument()
  expect(within(sdtv).getByText('Prefer largest')).toBeInTheDocument()
})
