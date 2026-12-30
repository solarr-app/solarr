import { useEffect } from 'react'

/**
 * Keeps what takes the keyboard focus clear of what lies over the page at its
 * top and of the dock at its foot, and toasts above that dock: the document
 * scrolls on a phone, under both.
 */
export function useDockRoom(hasDock: boolean, top: string) {
  useEffect(() => {
    if (!hasDock) return
    const root = document.documentElement.style
    root.setProperty('scroll-padding-block', `${top} 6rem`)
    root.setProperty('--page-dock-h', 'calc(3.5rem + max(0.75rem, env(safe-area-inset-bottom)))')
    return () => {
      root.removeProperty('--page-dock-h')
      root.removeProperty('scroll-padding-block')
    }
  }, [hasDock, top])
}
