import { runInNewContext } from 'node:vm'

import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vite-plus/test'

import { setMedia } from '../test/media'
import {
  appearanceBootstrapScript,
  colorSchemeQuery,
  contrastQuery,
  parseAppearance,
  reducedMotionQuery,
  storageKey,
  writeAppearance,
} from './appearance'
import { AppearanceProvider, useAppearance } from './appearance-context'

function Probe() {
  const { appearance, resolvedTheme, setDensity, setTheme } = useAppearance()
  return (
    <div>
      <p data-testid="resolved">{resolvedTheme}</p>
      <p data-testid="preference">{`${appearance.theme}/${appearance.density}`}</p>
      <button
        onClick={() => {
          setTheme('high-contrast')
        }}
        type="button"
      >
        contrast
      </button>
      <button onClick={() => setTheme('light')} type="button">
        light
      </button>
      <button
        onClick={() => {
          setDensity('compact')
        }}
        type="button"
      >
        compact
      </button>
    </div>
  )
}

test('a corrupt or partial stored preference degrades to the default', () => {
  expect(parseAppearance(null)).toEqual({ density: 'comfortable', theme: 'system' })
  expect(parseAppearance('not json')).toEqual({ density: 'comfortable', theme: 'system' })
  expect(parseAppearance('{"theme":"neon","density":"compact"}')).toEqual({
    density: 'compact',
    theme: 'system',
  })
})

test('the pre-paint bootstrap applies the stored preference before React runs', () => {
  writeAppearance({ density: 'compact', theme: 'dark' })
  setMedia({ [reducedMotionQuery]: true })

  runInNewContext(appearanceBootstrapScript, { document, window })

  expect(document.documentElement.dataset).toMatchObject({
    density: 'compact',
    motion: 'reduced',
    theme: 'dark',
  })
})

test('the pre-paint bootstrap follows the system when nothing is stored', () => {
  setMedia({ [contrastQuery]: true })

  runInNewContext(appearanceBootstrapScript, { document, window })

  expect(document.documentElement.dataset).toMatchObject({
    density: 'comfortable',
    motion: 'full',
    theme: 'high-contrast',
  })
})

test('a stored preference survives a reload and a system change is picked up live', async () => {
  writeAppearance({ density: 'compact', theme: 'system' })
  setMedia({ [colorSchemeQuery]: true, [contrastQuery]: false, [reducedMotionQuery]: false })

  render(
    <AppearanceProvider>
      <Probe />
    </AppearanceProvider>,
  )

  expect(await screen.findByTestId('resolved')).toHaveTextContent('dark')
  expect(screen.getByTestId('preference')).toHaveTextContent('system/compact')
  expect(document.documentElement.dataset.theme).toBe('dark')
  expect(document.documentElement.dataset.density).toBe('compact')
  expect(document.documentElement.dataset.motion).toBe('full')

  act(() => setMedia({ [colorSchemeQuery]: false }))
  expect(screen.getByTestId('resolved')).toHaveTextContent('light')
  act(() => setMedia({ [contrastQuery]: true }))
  expect(screen.getByTestId('resolved')).toHaveTextContent('high-contrast')
  act(() => {
    setMedia({ [colorSchemeQuery]: true, [reducedMotionQuery]: true })
  })

  expect(screen.getByTestId('resolved')).toHaveTextContent('high-contrast')
  expect(document.documentElement.dataset.motion).toBe('reduced')
})

test('an explicit choice is written to storage and stops following the system', async () => {
  setMedia({ [colorSchemeQuery]: true })
  const user = userEvent.setup()
  render(
    <AppearanceProvider>
      <Probe />
    </AppearanceProvider>,
  )
  expect(await screen.findByTestId('resolved')).toHaveTextContent('dark')

  await user.click(screen.getByRole('button', { name: 'contrast' }))
  await user.click(screen.getByRole('button', { name: 'compact' }))

  expect(screen.getByTestId('resolved')).toHaveTextContent('high-contrast')
  expect(document.documentElement.dataset.theme).toBe('high-contrast')
  expect(JSON.parse(globalThis.localStorage.getItem(storageKey) ?? '{}')).toEqual({
    density: 'compact',
    theme: 'high-contrast',
  })

  // An explicit light preference wins even over both dark and contrast system preferences.
  await user.click(screen.getByRole('button', { name: 'light' }))
  act(() => setMedia({ [contrastQuery]: true }))
  expect(screen.getByTestId('resolved')).toHaveTextContent('light')
  expect(document.documentElement.dataset.theme).toBe('light')
  expect(JSON.parse(globalThis.localStorage.getItem(storageKey) ?? '{}')).toEqual({
    density: 'compact',
    theme: 'light',
  })
})

test('the pre-paint bootstrap syncs the theme-color meta tag and tolerates its absence', () => {
  const meta = document.createElement('meta')
  meta.setAttribute('name', 'theme-color')
  meta.setAttribute('content', '#09090b')
  document.head.append(meta)
  try {
    writeAppearance({ density: 'comfortable', theme: 'light' })
    runInNewContext(appearanceBootstrapScript, { document, window })
    expect(meta.getAttribute('content')).toBe('#fafafa')

    writeAppearance({ density: 'comfortable', theme: 'dark' })
    runInNewContext(appearanceBootstrapScript, { document, window })
    expect(meta.getAttribute('content')).toBe('#09090b')

    writeAppearance({ density: 'comfortable', theme: 'high-contrast' })
    runInNewContext(appearanceBootstrapScript, { document, window })
    expect(meta.getAttribute('content')).toBe('#ffffff')
  } finally {
    meta.remove()
  }

  expect(() => runInNewContext(appearanceBootstrapScript, { document, window })).not.toThrow()
})

test('switching themes updates the theme-color meta tag live', async () => {
  const meta = document.createElement('meta')
  meta.setAttribute('name', 'theme-color')
  meta.setAttribute('content', '#09090b')
  document.head.append(meta)
  setMedia({ [colorSchemeQuery]: true })
  const user = userEvent.setup()

  try {
    render(
      <AppearanceProvider>
        <Probe />
      </AppearanceProvider>,
    )

    expect(await screen.findByTestId('resolved')).toHaveTextContent('dark')
    expect(meta.getAttribute('content')).toBe('#09090b')

    await user.click(screen.getByRole('button', { name: 'contrast' }))
    expect(meta.getAttribute('content')).toBe('#ffffff')

    await user.click(screen.getByRole('button', { name: 'light' }))
    expect(meta.getAttribute('content')).toBe('#fafafa')
  } finally {
    meta.remove()
  }
})
