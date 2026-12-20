import { render, screen } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { expect, test } from 'vite-plus/test'

import { markGeometry, SolarrMark } from './logo'

/** The suite runs from the workspace root and from `frontend/`. */
function readFavicon(): string {
  for (const candidate of ['frontend/public/favicon.svg', 'public/favicon.svg']) {
    try {
      return readFileSync(resolve(process.cwd(), candidate), 'utf8')
    } catch {
      continue
    }
  }
  throw new Error('favicon.svg not found from the current working directory')
}

test('the mark is decoration unless it is given a name to stand alone with', () => {
  const { container, rerender } = render(<SolarrMark className="size-9" />)
  const svg = container.querySelector('svg')
  expect(svg).toHaveAttribute('aria-hidden', 'true')
  expect(svg).not.toHaveAttribute('role')
  expect(screen.queryByRole('img')).toBeNull()

  rerender(<SolarrMark label="Solarr home" />)
  expect(screen.getByRole('img', { name: 'Solarr home' })).not.toHaveAttribute('aria-hidden')
})

test('both drawings are a disc and rays in the accent over an ink horizon', () => {
  for (const variant of ['full', 'compact'] as const) {
    const { container, unmount } = render(<SolarrMark variant={variant} />)
    const shape = markGeometry[variant]
    const svg = container.querySelector('svg')
    expect(svg).toHaveAttribute('viewBox', shape.viewBox)
    const accent = svg?.querySelector('g.fill-accent')
    // Disc first, then one shape per ray, all in the accent token.
    expect([...(accent?.querySelectorAll('path') ?? [])].map((p) => p.getAttribute('d'))).toEqual([
      shape.disc,
      ...shape.rays,
    ])
    expect(svg?.querySelector('rect')).toHaveClass('fill-fg')
    unmount()
  }
})

test('the favicon is the compact mark, shape for shape', () => {
  // A tab has no theme tokens, so the favicon is a static copy; this keeps the
  // copy from drifting away from the mark the interface draws.
  const favicon = readFavicon()
  const { compact } = markGeometry
  expect(favicon).toContain(`viewBox="${compact.viewBox}"`)
  const paths = [...favicon.matchAll(/<path class="sun" d="([^"]+)"/g)].map((m) => m[1])
  expect(paths).toEqual([compact.disc, ...compact.rays])
  const { height, width, x, y } = compact.horizon
  expect(favicon).toContain(
    `<rect class="horizon" x="${x}" y="${y}" width="${width}" height="${height}"/>`,
  )
  // Dark tabs get the dark token values, or the ink horizon would vanish.
  expect(favicon).toMatch(/prefers-color-scheme: dark/)
})
