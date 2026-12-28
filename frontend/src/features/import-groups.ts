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

/** A unit the host would not decide about, whose files a person may take apart. */
export function isUnsureUnit(file: ManualImportFileResponse): boolean {
  return file.parts.length > 1 && file.proposal === null && file.reason !== ''
}

/** A unit taken apart: each of its files as a loose row. One file stays as it is. */
export function separate(file: ManualImportFileResponse): ManualImportFileResponse[] {
  if (file.parts.length === 0) return [file]
  return file.parts.map((part) => ({ ...file, parts: [], path: part.path, size: part.size }))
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
 *
 * ``apart`` names the units a person took apart. Their files stay in the unit's
 * group, joined there by the loose files of its folder that match nothing, so
 * that any of them can be ticked together.
 */
export function importGroups(
  t: Translate,
  files: readonly ManualImportFileResponse[],
  apart: ReadonlySet<string>,
): readonly ImportGroup[] {
  const groups = new Map<string, Place & ImportGroup & { files: ManualImportFileResponse[] }>()
  const loose = looseFolders(files)
  // Where the files of the units taken apart go, by the folder of each unit.
  const homes = new Map<string, Place>()
  for (const file of files) {
    if (!apart.has(file.path)) continue
    const home = commonFolder(file.parts.map((part) => part.path)) ?? ''
    if (!homes.has(home)) homes.set(home, { ...placeOf(t, file), isMixed: true })
  }
  const placed = (file: ManualImportFileResponse): Place => {
    if (apart.has(file.path)) {
      const home = homes.get(commonFolder(file.parts.map((part) => part.path)) ?? '')
      if (home !== undefined) return home
    }
    if (!isLoose(file) || file.candidates.length > 0) return placeOf(t, file)
    const folder = folderOf(file.path)
    const together = loose.get(folder)
    return (
      homes.get(folder) ??
      (together === undefined ? placeOf(t, file) : loosePlace(t, folder, together))
    )
  }
  for (const file of files) {
    const need = needOf(file)
    const place = placed(file)
    const rows = apart.has(file.path) ? separate(file) : [file]
    const id = `${need}:${place.key}`
    const group = groups.get(id)
    if (group === undefined) groups.set(id, { ...place, files: rows, id, need })
    else {
      group.files.push(...rows)
      group.isMixed ||= place.isMixed
    }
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
