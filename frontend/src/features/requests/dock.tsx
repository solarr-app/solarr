import type { ReactNode } from 'react'

/**
 * A page's own controls at the foot of a phone's screen, above its safe area.
 * The page leaves room below its content for it (`useDockRoom`).
 */
export function Dock({ children, testId }: Readonly<{ children: ReactNode; testId: string }>) {
  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-0 z-20 bg-linear-to-t from-surface from-30% to-transparent px-2 pt-6 pb-[max(0.75rem,env(safe-area-inset-bottom))] min-[24rem]:px-3">
      <div
        className="pointer-events-auto mx-auto flex max-w-md items-center gap-1.5 rounded-lg border border-border-strong bg-surface-overlay p-1.5 shadow-overlay min-[24rem]:gap-2 min-[24rem]:p-2"
        data-testid={testId}
      >
        {children}
      </div>
    </div>
  )
}
