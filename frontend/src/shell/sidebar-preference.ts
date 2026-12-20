/**
 * Whether the wide sidebar is folded down to its icon rail.
 *
 * A per-browser layout choice, kept apart from appearance: it changes no token
 * and has no system default to follow, and the phone drawer ignores it.
 * Storage is absent during prerendering and can throw in a locked-down
 * profile, so both directions are best effort and the default is expanded.
 */
export const sidebarStorageKey = 'solarr.sidebar'

export function readSidebarCollapsed(
  storage: Storage | undefined = globalThis.localStorage,
): boolean {
  try {
    return storage?.getItem(sidebarStorageKey) === 'collapsed'
  } catch {
    return false
  }
}

export function writeSidebarCollapsed(
  collapsed: boolean,
  storage: Storage | undefined = globalThis.localStorage,
): void {
  try {
    storage?.setItem(sidebarStorageKey, collapsed ? 'collapsed' : 'expanded')
  } catch {
    // A rejected write only costs durability; the session keeps the choice.
  }
}
