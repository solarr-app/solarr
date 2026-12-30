import type { ReactNode } from 'react'

/**
 * A page's own controls at the foot of a phone's screen, above its safe area.
 * The page leaves room below its content for it (`useDockRoom`).
 */
export function Dock({ children, testId }: Readonly<{ children: ReactNode; testId: string }>) {
  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-0 z-20 bg-linear-to-t from-surface from-30% to-transparent px-3 pt-6 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
      <div
        className="pointer-events-auto mx-auto flex max-w-md items-center gap-2 rounded-lg border border-border-strong bg-surface-overlay p-2 shadow-overlay"
        data-testid={testId}
      >
        {children}
      </div>
    </div>
  )
}
