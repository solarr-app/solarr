import { useLayoutEffect, useRef, type ReactNode } from 'react'

export type SelectionToolbarProps = {
  label: string
  active: boolean
  children: ReactNode
}

/**
 * Expand selection actions smoothly once something is selected.
 *
 * Idle, it takes no room: the list's own count and row boxes already say how
 * to start, and a second "0 selected" line only repeated them. The
 * actions follow the reader down the list from the `sm` breakpoint; on a
 * narrow phone they wrap tall enough to cover the very row being chosen, so
 * there they stay above the list.
 */
export function SelectionToolbar({ active, children, label }: SelectionToolbarProps) {
  const toolbar = useRef<HTMLDivElement>(null)
  const actions = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    // Without scrolling: idle, the toolbar sits above the list, and a reader who
    // cleared a selection far down it stays where they were.
    if (!active && actions.current?.contains(document.activeElement))
      toolbar.current?.focus({ preventScroll: true })
  }, [active])

  return (
    <div
      aria-label={label}
      data-testid="selection-toolbar"
      className={[
        'grid min-w-0',
        active
          ? 'sm:sticky sm:top-[calc(var(--shell-bar-h,3.5rem)+0.5rem)] sm:z-10'
          : // Out of the flow: an empty box would still take its list's gap twice.
            'absolute w-0 overflow-hidden',
      ].join(' ')}
      ref={toolbar}
      role="region"
      tabIndex={-1}
    >
      <div
        aria-hidden={!active}
        className={[
          'grid transition-[grid-template-rows,opacity] duration-200 ease-standard motion-reduce:transition-none',
          active ? 'grid-rows-[1fr] opacity-100' : 'grid-rows-[0fr] opacity-0',
        ].join(' ')}
        inert={!active}
        ref={actions}
      >
        <div className="min-h-0 overflow-hidden">
          <div className="grid min-w-0 gap-2 rounded-lg border border-accent/45 bg-surface-overlay/95 px-3.5 py-2.5 shadow-overlay backdrop-blur-md">
            {children}
          </div>
        </div>
      </div>
    </div>
  )
}
