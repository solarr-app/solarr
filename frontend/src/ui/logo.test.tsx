import { render, screen } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { expect, test } from 'vite-plus/test'

import { markGeometry, SolarrMark } from './logo'

/** The suite runs from the workspace root and from `frontend/`. */
function readFrontendFile(path: string): string {
  for (const candidate of [`frontend/${path}`, path]) {
    try {
      return readFileSync(resolve(process.cwd(), candidate), 'utf8')
    } catch {
      continue
    }
  }
  throw new Error(`${path} not found from the current working directory`)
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

test('the mark is a sun in the accent behind spines in the ink', () => {
  const { container } = render(<SolarrMark />)
  expect(container.querySelector('svg')).toHaveAttribute('viewBox', markGeometry.viewBox)
  expect(container.querySelector('path.fill-accent')).toHaveAttribute('d', markGeometry.sun)
  const spines = [...container.querySelectorAll('g.fill-fg path')].map((p) => p.getAttribute('d'))
  expect(spines).toEqual([...markGeometry.spines])
})

test('the favicon is the mark, shape for shape', () => {
  // A tab has no theme tokens, so the favicon is a static copy; this keeps the
  // copy from drifting away from the mark the interface draws.
  const favicon = readFrontendFile('public/favicon.svg')
  expect(favicon).toContain(`viewBox="${markGeometry.viewBox}"`)
  const paths = [...favicon.matchAll(/<path class="(sun|spine)" d="([^"]+)"/g)]
  expect(paths.map((m) => [m[1], m[2]])).toEqual([
    ['sun', markGeometry.sun],
    ...markGeometry.spines.map((spine) => ['spine', spine]),
  ])
  // Dark tabs get the dark token values, or the ink spines would vanish.
  expect(favicon).toMatch(/prefers-color-scheme: dark/)
})

test('the favicon carries the light and dark token colours', () => {
  const favicon = readFrontendFile('public/favicon.svg')
  const tokens = readFrontendFile('src/design/tokens.css')
  const token = (theme: string, name: string) => {
    const block = tokens.split(`:root[data-theme='${theme}'] {`)[1]?.split('}')[0]
    const value = block?.match(new RegExp(`--solarr-${name}: (#[0-9a-f]{6});`))?.[1]
    expect(value, `${theme} ${name}`).toBeDefined()
    return value
  }
  const fills = [...favicon.matchAll(/\.(sun|spine) \{ fill: (#[0-9a-f]{6}) \}/g)]
  // The light pair comes first; the dark pair overrides it in the media query.
  expect(fills.map((m) => [m[1], m[2]])).toEqual([
    ['sun', token('light', 'accent')],
    ['spine', token('light', 'fg')],
    ['sun', token('dark', 'accent')],
    ['spine', token('dark', 'fg')],
  ])
})
