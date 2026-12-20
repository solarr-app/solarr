import { useQuery } from '@tanstack/react-query'

import { downloadQuery } from '../api/queries'
import { useTranslate } from '../i18n/i18n-context'

/**
 * Whether deleting an imported or failed entry's data would cut its seeding
 * short (ADR-0071 Decision 3).
 *
 * Removal with data reaches such an entry's transfer at once, because a
 * person asked; a private tracker may count a torrent removed before its share
 * limit as a hit and run. So the dialog says so before the choice is confirmed,
 * and stays quiet only when the client says it is finished with the transfer.
 * Read once when shown, not polled: the dialog is open for seconds.
 *
 * A failed entry's transfer may never have finished, which is not seeding, so
 * one the client reports in any other state is not warned about. An unreadable
 * one is: the client may answer again by the time the removal reaches it.
 */
export function SeedingWarning({
  acquisitionId,
  failed,
}: Readonly<{ acquisitionId: string; failed: boolean }>) {
  const t = useTranslate()
  const query = useQuery({ ...downloadQuery(acquisitionId), gcTime: 0, refetchInterval: false })
  if (query.isPending) {
    return <p className="text-body-sm text-fg-muted">{t('seeding.checking')}</p>
  }
  const reading = query.data
  if (reading?.available === true && reading.seed_goal_met === true) return null
  if (failed && reading?.available === true && reading.state !== 'completed') return null
  const seeding = reading?.available === true && reading.seed_goal_met === false
  return (
    <p className="text-body-sm text-status-attention">
      {t(seeding ? 'seeding.notMet' : 'seeding.unknown')}
    </p>
  )
}

/** Several entries at once: no per-entry reads, one line for the settled ones. */
export function SeedingNote() {
  const t = useTranslate()
  return <p className="text-body-sm text-status-attention">{t('seeding.selection')}</p>
}
