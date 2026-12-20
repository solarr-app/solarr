import type {
  ManualImportCandidateResponse,
  ManualImportFileResponse,
  ManualImportReadingResponse,
} from '../api/generated/types.gen'
import { groupLabel, mediaKindLabel } from '../i18n/host-words'
import type { Translate } from '../i18n/i18n-context'
import { itemSubject, titleWithYear } from './subject'

/** What a scan left a file waiting for. */
export type ImportNeed = 'attention' | 'ready' | 'done'

/** Files a person decides about together: one title's section, or one title nobody has. */
export type ImportGroup = {
  id: string
  need: ImportNeed
  label: string
  files: readonly ManualImportFileResponse[]
  /** Set for files no library title matches: what they say they are, if anything. */
  unmatched: { reading: ManualImportReadingResponse | null } | null
  /** Whether the rows name different titles, so each has to say its own. */
  isMixed: boolean
}

const needs: readonly ImportNeed[] = ['attention', 'ready', 'done']

function needOf(file: ManualImportFileResponse): ImportNeed {
  if (file.proposal === null || file.proposal.status === 'blocked') return 'attention'
  return file.proposal.status === 'ready' ? 'ready' : 'done'
}

export function candidateTitle(candidate: ManualImportCandidateResponse): string {
  return titleWithYear(candidate.title, candidate.year)
}

type Place = Omit<ImportGroup, 'files' | 'id' | 'need'> & { key: string; order: number }

function placeOf(t: Translate, file: ManualImportFileResponse): Place {
  const [candidate, ...others] = file.candidates
  if (candidate === undefined) {
    const { reading } = file
    const label =
      reading === null ? t('import.group.untitled') : titleWithYear(reading.title, reading.year)
    return {
      isMixed: true,
      key: `unmatched:${label.toLowerCase()}`,
      label,
      order: 0,
      unmatched: { reading },
    }
  }
  if (others.length > 0) {
    const titles = [...new Set(file.candidates.map(candidateTitle))].sort().join(' / ')
    return {
      isMixed: true,
      key: `ambiguous:${titles}`,
      label: titles,
      order: 0,
      unmatched: null,
    }
  }
  // A title that is its one item has nothing to divide: a shelf of films is one
  // group, not a heading over every file.
  if (candidate.group === null && candidate.item_summary === '') {
    const label = mediaKindLabel(t, candidate.owner)
    return { isMixed: true, key: `kind:${candidate.owner}`, label, order: 0, unmatched: null }
  }
  const { group } = candidate
  return {
    isMixed: false,
    key: `${candidate.target}:${group?.key ?? ''}`,
    label: itemSubject(candidateTitle(candidate), group === null ? null : groupLabel(t, group)),
    order: group?.order ?? 0,
    unmatched: null,
  }
}

/**
 * A scan as groups, what needs a person first.
 *
 * From what the scan answered and never from the corrections made since: a file
 * that moved to another group as it was corrected would take the row, and the
 * focus, out from under the person correcting it.
 */
export function importGroups(
  t: Translate,
  files: readonly ManualImportFileResponse[],
): readonly ImportGroup[] {
  const groups = new Map<string, Place & ImportGroup & { files: ManualImportFileResponse[] }>()
  for (const file of files) {
    const need = needOf(file)
    const place = placeOf(t, file)
    const id = `${need}:${place.key}`
    const group = groups.get(id)
    if (group === undefined) groups.set(id, { ...place, files: [file], id, need })
    else group.files.push(file)
  }
  return [...groups.values()].sort(
    (left, right) =>
      needs.indexOf(left.need) - needs.indexOf(right.need) ||
      titleOf(left).localeCompare(titleOf(right)) ||
      left.order - right.order,
  )
}

function titleOf(group: ImportGroup): string {
  return group.files[0]?.candidates[0]?.title ?? group.label
}

/** The folder every path is in, or null where they share none. */
export function commonFolder(paths: readonly string[]): string | null {
  const [first, ...rest] = paths.map((path) => path.split('/').slice(0, -1))
  if (first === undefined) return null
  let shared = first.length
  for (const parts of rest) {
    let index = 0
    while (index < shared && parts[index] === first[index]) index += 1
    shared = index
  }
  return first.slice(0, shared).join('/') || null
}
