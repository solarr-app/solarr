import { vi } from 'vite-plus/test'

/**
 * A controllable `matchMedia`. jsdom has none, and the shell, the theme
 * resolution and the reduced-motion token all read media queries, so tests need
 * to set them and to fire changes.
 */
const state = new Map<string, boolean>()
const listeners = new Set<() => void>()

export function installMatchMedia(): void {
  vi.stubGlobal('matchMedia', (query: string) => ({
    addEventListener: (_type: string, listener: () => void) => {
      listeners.add(listener)
    },
    addListener: () => undefined,
    dispatchEvent: () => false,
    matches: state.get(query) ?? false,
    media: query,
    onchange: null,
    removeEventListener: (_type: string, listener: () => void) => {
      listeners.delete(listener)
    },
    removeListener: () => undefined,
  }))
}

/** Sets query results and notifies subscribers, as a real browser would. */
export function setMedia(next: Readonly<Record<string, boolean>>): void {
  for (const [query, matches] of Object.entries(next)) state.set(query, matches)
  for (const listener of listeners) listener()
}

export function resetMedia(): void {
  state.clear()
  listeners.clear()
}
