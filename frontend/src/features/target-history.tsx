import { narrowDataQuery, useMediaQuery } from '../design/use-media-query'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { historyQuery } from '../api/queries'
import type { TargetDetail } from '../api/reads'
import { useTranslate } from '../i18n/i18n-context'
import { Disclosure } from '../ui'
import { HistoryLog } from './history-page'
import { ReadState } from './read-state'

/** Short enough to leave the title's items in reach; the rest is paged. */
const TARGET_HISTORY_PAGE_SIZE = 10

/**
 * What happened to this title: its grabs, imports and failures, newest first.
 *
 * The host's History read narrowed to the title (`target`), so the total and
 * the pages are the title's own rather than a filter over one global page.
 * Sonarr and Radarr answer the same question from a title (Radarr's
 * `MovieHistoryModal`, Sonarr's series and season history). Each row names the
 * items it concerns.
 *
 * Kept folded until opened: reading a title's history is heavy and most visits
 * are for the title's items or settings rather than its past activity.
 */
export function TargetHistory({ detail }: Readonly<{ detail: TargetDetail }>) {
  const t = useTranslate()
  const isNarrow = useMediaQuery(narrowDataQuery)
  return (
    <Disclosure
      data-testid="target-history"
      hint={t('target.history.description')}
      isFlat={isNarrow}
      label={t('target.history.title')}
    >
      <TargetHistoryLog target={detail.target} />
    </Disclosure>
  )
}

function TargetHistoryLog({ target }: Readonly<{ target: string }>) {
  const t = useTranslate()
  const [page, setPage] = useState(1)
  const query = useQuery(historyQuery({ page, pageSize: TARGET_HISTORY_PAGE_SIZE, target }))
  return (
    <ReadState
      data={query.data}
      error={query.error}
      isPending={query.isPending}
      onRetry={() => void query.refetch()}
      pending="rows"
      subject={t('target.history.pending')}
    >
      {(answer) => (
        <HistoryLog
          emptyTitle={t('target.history.empty')}
          isOneTitle
          onPage={setPage}
          page={answer}
        />
      )}
    </ReadState>
  )
}
