import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { expect, test } from 'vite-plus/test'

/**
 * Read as text rather than imported: the token file is the contract, and the
 * Tailwind transform would replace the theme blocks these assertions check.
 * Both paths exist because the suite runs from the workspace root and from
 * `frontend/`.
 */
function readTokens(): string {
  for (const candidate of ['frontend/src/design/tokens.css', 'src/design/tokens.css']) {
    try {
      return readFileSync(resolve(process.cwd(), candidate), 'utf8')
    } catch {
      continue
    }
  }
  throw new Error('tokens.css not found from the current working directory')
}

const tokens = readTokens()

function readSource(path: string): string {
  for (const root of ['frontend/src', 'src']) {
    try {
      return readFileSync(resolve(process.cwd(), root, path), 'utf8')
    } catch {
      continue
    }
  }
  throw new Error(`${path} not found from the current working directory`)
}

function blockFor(selector: string): string {
  const start = tokens.indexOf(selector)
  expect(start, selector).toBeGreaterThan(-1)
  const open = tokens.indexOf('{', start)
  const close = tokens.indexOf('}', open)
  return tokens.slice(open, close)
}

function tokenNames(selector: string): string[] {
  return [...blockFor(selector).matchAll(/--solarr-[a-z0-9-]+/g)].map((match) => match[0]).sort()
}

test('every theme defines the same semantic tokens', () => {
  const light = tokenNames(":root[data-theme='light']")
  expect(light.length).toBeGreaterThan(20)
  expect(tokenNames(":root[data-theme='dark']")).toEqual(light)
  expect(tokenNames(":root[data-theme='high-contrast']")).toEqual(light)
})

test('each theme declares its colour scheme so form controls and scrollbars follow', () => {
  expect(blockFor(":root[data-theme='light']")).toContain('color-scheme: light')
  expect(blockFor(":root[data-theme='dark']")).toContain('color-scheme: dark')
  expect(blockFor(":root[data-theme='high-contrast']")).toContain('color-scheme: light')
})

test('high contrast replaces elevation with a border rather than a shadow', () => {
  expect(blockFor(":root[data-theme='high-contrast']")).toContain('--solarr-shadow-raised: none')
})

test('reduced motion is expressed by zeroing the duration tokens', () => {
  expect(blockFor(":root[data-motion='reduced']")).toContain('--solarr-duration-fast: 0ms')
  expect(tokens).toContain('@media (prefers-reduced-motion: reduce)')
})

test('spotlight motion keyframes exist and are disabled under reduced motion', () => {
  expect(tokens).toContain('@keyframes solarr-spotlight-enter-next')
  expect(tokens).toContain('@keyframes solarr-spotlight-enter-prev')
  expect(tokens).toContain('@keyframes solarr-spotlight-fade')
  expect(tokens).toContain('@keyframes solarr-spotlight-progress')
  expect(tokens).toContain('[data-spotlight-animated]')
  // Progress keyframe is referenced via inline animation style, so it must live
  // outside @theme inline or Tailwind v4 tree-shakes it from the built CSS.
  const themeEnd = tokens.indexOf('\n}\n', tokens.indexOf('@theme inline'))
  const progressPos = tokens.indexOf('@keyframes solarr-spotlight-progress')
  expect(themeEnd).toBeGreaterThan(-1)
  expect(progressPos).toBeGreaterThan(themeEnd)
})

test('the density axis only changes what a row is made of', () => {
  // A closed list on purpose: density is the height of a row and of the things
  // sized against one — the control, the two paddings, and the cover art a row
  // carries. Anything else changing with it would be a second theme.
  expect(tokenNames(":root[data-density='compact']")).toEqual([
    '--solarr-control-height',
    '--solarr-panel-padding',
    '--solarr-poster-md',
    '--solarr-poster-sm',
    '--solarr-row-padding',
  ])
})

test('long and pseudo-localized strings wrap instead of widening the layout', () => {
  expect(tokens).toContain('overflow-wrap: anywhere')
})

test('the default Tailwind palette is removed so feature code cannot reach a raw colour', () => {
  expect(tokens).toContain('--color-*: initial')
  expect(tokens).toContain('--text-*: initial')
})

test('backdrops dim in every theme instead of borrowing the foreground colour', () => {
  // A backdrop built from fg is a light wash in the dark theme: it brightens
  // the page it is meant to dim.
  for (const theme of ['light', 'dark', 'high-contrast']) {
    const scrim = /--solarr-scrim:\s*([^;]+);/.exec(blockFor(`:root[data-theme='${theme}']`))?.[1]
    expect(scrim, theme).toMatch(/^rgb\((0 0 0|16 20 26) \/ 0\.\d+\)$/)
  }
  expect(readSource('ui/overlay.ts')).toContain('bg-scrim')
  for (const file of ['modal-dialog.tsx', 'drawer.tsx', 'bottom-sheet.tsx']) {
    const source = readSource(`ui/${file}`)
    expect(source, file).toContain('scrimClass')
    expect(source, file).not.toMatch(/bg-fg\//)
  }
})
