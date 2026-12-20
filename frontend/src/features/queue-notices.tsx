import { createContext, useContext, useState, type ReactNode } from 'react'

import type { QueueNotice } from './queue-actions'

type QueueNotices = {
  notices: readonly QueueNotice[]
  notice: (next: QueueNotice) => void
  dismiss: (key: string) => void
}

function useNoticeState(): QueueNotices {
  const [notices, setNotices] = useState<readonly QueueNotice[]>([])
  return {
    dismiss: (key) => setNotices((current) => current.filter((item) => item.key !== key)),
    notice: (next) =>
      setNotices((current) => [next, ...current.filter((item) => item.key !== next.key)]),
    notices,
  }
}

const QueueNoticesContext = createContext<QueueNotices | null>(null)

/**
 * What row writes did, held above Downloads by the Activity section.
 *
 * The row may be gone when its write settles, and so may the page: a person
 * who starts an import and opens History meanwhile finds its outcome waiting
 * on Downloads when they come back, rather than lost with the unmounted page.
 */
export function QueueNoticesProvider({ children }: Readonly<{ children: ReactNode }>) {
  const value = useNoticeState()
  return <QueueNoticesContext.Provider value={value}>{children}</QueueNoticesContext.Provider>
}

/** The section's notices, or the page's own where it is drawn outside one. */
export function useQueueNotices(): QueueNotices {
  const own = useNoticeState()
  return useContext(QueueNoticesContext) ?? own
}
