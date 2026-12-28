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

const collator = new Intl.Collator(undefined, { numeric: true })

/** File names in the order a person counts them: 2 before 10. */
export function byName(left: ManualImportFileResponse, right: ManualImportFileResponse): number {
  return collator.compare(left.path, right.path)
}

/** How many files a row stands for. */
export function fileCount(file: ManualImportFileResponse): number {
  return file.parts.length || 1
}

/** A lone file the host would not decide about, which a person may group with others. */
export function isLoose(file: ManualImportFileResponse): boolean {
  return file.parts.length === 0 && file.proposal === null && file.reason !== ''
}

function folderOf(path: string): string {
  return path.slice(0, Math.max(0, path.lastIndexOf('/')))
}

/**
 * The folders holding several loose files nobody has a title for. Their names
 * each read as another title, so the folder is what they have in common.
 */
function looseFolders(files: readonly ManualImportFileResponse[]) {
  const held = new Map<string, ManualImportFileResponse[]>()
  for (const file of files) {
    if (!isLoose(file) || file.candidates.length > 0) continue
    const folder = folderOf(file.path)
    held.set(folder, [...(held.get(folder) ?? []), file])
  }
  return new Map([...held].filter(([, loose]) => loose.length > 1))
}

function loosePlace(
  t: Translate,
  folder: string,
  files: readonly ManualImportFileResponse[],
): Place {
  const [first, ...rest] = files.map((file) => file.reading)
  // A title to add is offered only where every file says the same one.
  const shared = rest.every((reading) => reading?.title === first?.title) ? (first ?? null) : null
  return {
    isMixed: true,
    key: `loose:${folder}`,
    label: folder === '' ? t('import.group.loose') : folder,
    order: 0,
    unmatched: { reading: shared },
  }
}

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
  const loose = looseFolders(files)
  for (const file of files) {
    const need = needOf(file)
    const together =
      isLoose(file) && file.candidates.length === 0 ? loose.get(folderOf(file.path)) : undefined
    const place =
      together === undefined ? placeOf(t, file) : loosePlace(t, folderOf(file.path), together)
    const id = `${need}:${place.key}`
    const group = groups.get(id)
    if (group === undefined) groups.set(id, { ...place, files: [file], id, need })
    else group.files.push(file)
  }
  for (const group of groups.values()) {
    if (group.files.some(isLoose)) group.files.sort(byName)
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
