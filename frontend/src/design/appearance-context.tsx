import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'

import {
  applyAppearance,
  colorSchemeQuery,
  defaultAppearance,
  contrastQuery,
  readAppearance,
  reducedMotionQuery,
  resolveTheme,
  systemAppearance,
  writeAppearance,
  type Appearance,
  type Density,
  type ResolvedTheme,
  type SystemAppearance,
  type ThemePreference,
} from './appearance'

type AppearanceValue = {
  appearance: Appearance
  resolvedTheme: ResolvedTheme
  reducedMotion: boolean
  setTheme: (theme: ThemePreference) => void
  setDensity: (density: Density) => void
}

const AppearanceContext = createContext<AppearanceValue | null>(null)

export function AppearanceProvider({ children }: Readonly<{ children: ReactNode }>) {
  // Read on the first render, not in an effect: the document already carries
  // the right tokens from the pre-paint bootstrap, and starting from the
  // defaults would repaint the shell in the wrong theme. Prerendering has
  // neither storage nor media queries, so it starts from the defaults.
  const [appearance, setAppearance] = useState<Appearance>(readAppearance)
  const [system, setSystem] = useState<SystemAppearance>(systemAppearance)

  useEffect(() => {
    setSystem(systemAppearance())
    const queries = [colorSchemeQuery, contrastQuery, reducedMotionQuery]
      .map((query) => globalThis.matchMedia?.(query))
      .filter((query): query is MediaQueryList => query !== undefined)
    const onChange = () => setSystem(systemAppearance())
    for (const query of queries) query.addEventListener('change', onChange)
    return () => {
      for (const query of queries) query.removeEventListener('change', onChange)
    }
  }, [])

  useEffect(() => {
    applyAppearance(document.documentElement, appearance, system)
  }, [appearance, system])

  const update = useCallback((next: Appearance) => {
    setAppearance(next)
    writeAppearance(next)
  }, [])

  const value = useMemo<AppearanceValue>(
    () => ({
      appearance,
      reducedMotion: system.prefersReducedMotion,
      resolvedTheme: resolveTheme(appearance.theme, system),
      setDensity: (density: Density) => update({ ...appearance, density }),
      setTheme: (theme: ThemePreference) => update({ ...appearance, theme }),
    }),
    [appearance, system, update],
  )

  return <AppearanceContext.Provider value={value}>{children}</AppearanceContext.Provider>
}

/**
 * The reader's density, for components that also render outside the app
 * shell (a bare component test): there it is the default.
 */
export function useDensity(): Density {
  return useContext(AppearanceContext)?.appearance.density ?? defaultAppearance.density
}

export function useAppearance(): AppearanceValue {
  const value = useContext(AppearanceContext)
  if (value === null) throw new Error('useAppearance requires an AppearanceProvider ancestor')
  return value
}
