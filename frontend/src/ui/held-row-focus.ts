import { useEffect, useRef, type FocusEvent, type RefObject } from 'react'

/** Marks one row of a list the held focus can land on; its value names the row. */
const rowKeyAttribute = 'data-row-key'
/** Marks the part of a row that holds its actions, preferred as a landing. */
const rowActionsAttribute = 'data-row-actions'

/**
 * Keep keyboard focus in a list when the control holding it disappears.
 *
 * A removal deletes its row and an import can take a queue entry out of view,
 * so the focused control is unmounted and focus falls to `<body>`. This remembers the row
   of the last focused control in `region`; when
 * that control is gone and nothing else took focus, focus moves to the same
 * row's actions, else the row now at its place (the next one), else the
 * previous, else the first control of the region — the page control that
 * makes the next row, or the empty state's link. A control blurred on purpose
 * is still connected, so it is left alone.
 *
 * Rows carry `data-row-key` (DataTable sets it from `rowKey`), and a row's
 * actions `data-row-actions`. Spread the returned handlers on the region.
 */
export function useHeldRowFocus(region: RefObject<HTMLElement | null>) {
  const held = useRef<{ control: Element; key: string | null; index: number } | null>(null)
  const observed = useRef<{ root: HTMLElement; observer: MutationObserver } | null>(null)

  // Reads only refs, so the observer's first copy stays current.
  const restore = () => {
    const last = held.current
    const root = region.current
    if (last === null || root === null || last.control.isConnected) return
    if (document.activeElement !== null && document.activeElement !== document.body) return
    held.current = null
    const rows = [...root.querySelectorAll(`[${rowKeyAttribute}]`)]
    // A control outside every row (a form's dismissed error, a filter chip)
    // hands focus to the region's first control, not to some row.
    const same = rows.find((row) => row.getAttribute(rowKeyAttribute) === last.key)
    const landing =
      last.key === null ? root : (same ?? rows[Math.min(last.index, rows.length - 1)] ?? root)
    // In a row, its actions come first: the control that vanished was most
    // likely one of them (a removed row's ⋮, an imported entry's Import).
    const actions = landing === root ? null : landing.querySelector(`[${rowActionsAttribute}]`)
    ;((actions === null ? null : focusable(actions)) ?? focusable(landing))?.focus()
  }

  // On every render of the region's owner, and on any change inside the
  // region: a row that unmounts its own control re-renders only itself. A dialog closing
  // outside the region is seen by the first.
  useEffect(() => {
    restore()
    const root = region.current
    if (observed.current?.root === root) return
    observed.current?.observer.disconnect()
    observed.current = null
    if (root === null) return
    const observer = new MutationObserver(restore)
    observer.observe(root, { childList: true, subtree: true })
    observed.current = { observer, root }
  })
  // Forgotten as well as disconnected, so a remount (StrictMode, <Activity>)
  // observes the region again.
  useEffect(
    () => () => {
      observed.current?.observer.disconnect()
      observed.current = null
    },
    [],
  )

  const onFocus = (event: FocusEvent<HTMLElement>) => {
    // React bubbles focus out of portals; a row's dialog is not the row, and
    // the control that opened it is what focus returns to.
    if (!event.currentTarget.contains(event.target)) return
    const row = event.target.closest(`[${rowKeyAttribute}]`)
    const rows = [...event.currentTarget.querySelectorAll(`[${rowKeyAttribute}]`)]
    held.current = {
      control: event.target,
      key: row?.getAttribute(rowKeyAttribute) ?? null,
      index: Math.max(0, row === null ? 0 : rows.indexOf(row)),
    }
  }

  // Focus the reader moved elsewhere on the page is theirs: a row removed
  // later must not pull it back. A row's menu or dialog is an overlay
  // rendered elsewhere in the document, and it hands focus back to its row.
  const onBlur = (event: FocusEvent<HTMLElement>) => {
    const next = event.relatedTarget
    if (next === null || event.currentTarget.contains(next)) return
    if (next.closest('[role="menu"], [role="dialog"], [role="alertdialog"]') !== null) return
    held.current = null
  }

  return { onBlur, onFocus }
}

function focusable(scope: Element): HTMLElement | null {
  const candidates = scope.querySelectorAll<HTMLElement>(
    [
      'button:not([disabled]):not([tabindex="-1"])',
      'input:not([disabled]):not([type="hidden"]):not([tabindex="-1"])',
      'select:not([disabled])',
      'textarea:not([disabled])',
      'summary',
      'a[href]',
      '[tabindex="0"]',
    ].join(', '),
  )
  // React Aria's hidden form inputs sit under aria-hidden; they are not landings.
  return [...candidates].find((element) => element.closest('[aria-hidden="true"]') === null) ?? null
}
