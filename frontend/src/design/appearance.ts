/**
 * Appearance preferences: theme, density and motion.
 *
 * The stored preference is what the operator chose, which includes choosing to
 * follow the operating system. Resolution happens at render time so a system
 * change is picked up without touching storage.
 */

export const themePreferences = ['system', 'light', 'dark', 'high-contrast'] as const
export const densityPreferences = ['comfortable', 'compact'] as const

export type ThemePreference = (typeof themePreferences)[number]
export type Density = (typeof densityPreferences)[number]
export type ResolvedTheme = Exclude<ThemePreference, 'system'>

export type Appearance = {
  theme: ThemePreference
  density: Density
}

export type SystemAppearance = {
  prefersDark: boolean
  prefersMoreContrast: boolean
  prefersReducedMotion: boolean
}

export const defaultAppearance: Appearance = { density: 'comfortable', theme: 'system' }

/** Surface color tokens mirrored into `<meta name="theme-color">` for browser chrome. */
export const themeColors: Readonly<Record<ResolvedTheme, string>> = {
  dark: '#09090b',
  'high-contrast': '#ffffff',
  light: '#fafafa',
}

export const storageKey = 'solarr.appearance'

export const colorSchemeQuery = '(prefers-color-scheme: dark)'
export const contrastQuery = '(prefers-contrast: more)'
export const reducedMotionQuery = '(prefers-reduced-motion: reduce)'

function isTheme(value: unknown): value is ThemePreference {
  return themePreferences.includes(value as ThemePreference)
}

function isDensity(value: unknown): value is Density {
  return densityPreferences.includes(value as Density)
}

/** Never throws: a corrupt or partial record degrades to the default. */
export function parseAppearance(raw: string | null): Appearance {
  if (raw === null) return defaultAppearance
  let parsed: unknown
  try {
    parsed = JSON.parse(raw)
  } catch {
    return defaultAppearance
  }
  if (typeof parsed !== 'object' || parsed === null) return defaultAppearance
  const record = parsed as Partial<Record<keyof Appearance, unknown>>
  return {
    density: isDensity(record.density) ? record.density : defaultAppearance.density,
    theme: isTheme(record.theme) ? record.theme : defaultAppearance.theme,
  }
}

/**
 * Storage is absent during prerendering and can throw in a locked-down browser
 * profile, so both directions are best effort.
 */
export function readAppearance(storage: Storage | undefined = globalThis.localStorage): Appearance {
  try {
    return parseAppearance(storage?.getItem(storageKey) ?? null)
  } catch {
    return defaultAppearance
  }
}

export function writeAppearance(
  appearance: Appearance,
  storage: Storage | undefined = globalThis.localStorage,
): void {
  try {
    storage?.setItem(storageKey, JSON.stringify(appearance))
  } catch {
    // A rejected write only costs durability; the session keeps the choice.
  }
}

/**
 * Runs before first paint, from the document head, so the shell is never
 * painted in the wrong theme and then corrected. It takes every input as an
 * argument: the function is serialized into the page, where module scope does
 * not exist.
 */
function appearanceBootstrap(
  key: string,
  dark: string,
  contrast: string,
  motion: string,
  colors: Readonly<Record<ResolvedTheme, string>>,
): void {
  try {
    const root = document.documentElement
    const matches = (query: string) => window.matchMedia(query).matches
    const stored: unknown = JSON.parse(window.localStorage.getItem(key) ?? '{}')
    const record = (typeof stored === 'object' && stored !== null ? stored : {}) as {
      theme?: unknown
      density?: unknown
    }
    const chosen = record.theme
    const resolved: ResolvedTheme =
      chosen === 'light' || chosen === 'dark' || chosen === 'high-contrast'
        ? chosen
        : matches(contrast)
          ? 'high-contrast'
          : matches(dark)
            ? 'dark'
            : 'light'
    root.dataset.theme = resolved
    root.dataset.density = record.density === 'compact' ? 'compact' : 'comfortable'
    root.dataset.motion = matches(motion) ? 'reduced' : 'full'
    const themeColor = document.querySelector('meta[name="theme-color"]')
    if (themeColor !== null) themeColor.setAttribute('content', colors[resolved])
  } catch {
    // No storage or no media queries: the stylesheet's own defaults stand.
  }
}

export const appearanceBootstrapScript = `(${appearanceBootstrap.toString()})(${[
  storageKey,
  colorSchemeQuery,
  contrastQuery,
  reducedMotionQuery,
  themeColors,
]
  .map((value) => JSON.stringify(value))
  .join(',')})`

export function systemAppearance(): SystemAppearance {
  const matches = (query: string) => globalThis.matchMedia?.(query).matches ?? false
  return {
    prefersDark: matches(colorSchemeQuery),
    prefersMoreContrast: matches(contrastQuery),
    prefersReducedMotion: matches(reducedMotionQuery),
  }
}

export function resolveTheme(theme: ThemePreference, system: SystemAppearance): ResolvedTheme {
  if (theme !== 'system') return theme
  if (system.prefersMoreContrast) return 'high-contrast'
  return system.prefersDark ? 'dark' : 'light'
}

/**
 * The document element owns the token state. Writing attributes rather than
 * inline custom properties keeps the cascade in `tokens.css`.
 */
export function applyAppearance(
  root: HTMLElement,
  appearance: Appearance,
  system: SystemAppearance,
): ResolvedTheme {
  const resolved = resolveTheme(appearance.theme, system)
  root.dataset.theme = resolved
  root.dataset.density = appearance.density
  root.dataset.motion = system.prefersReducedMotion ? 'reduced' : 'full'
  root.ownerDocument
    ?.querySelector('meta[name="theme-color"]')
    ?.setAttribute('content', themeColors[resolved])
  return resolved
}
