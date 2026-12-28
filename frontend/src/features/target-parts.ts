import type { ItemGroupRow, ItemRow, SearchOperation, TargetDetail, WantedRow } from '../api/reads'
import { operationOverlaps } from './search-operation-status'

/** One section of a target's items, as the media type divided them. */
export type ItemSection<TItem = ItemRow> = {
  /** Empty for the items the media type placed in no division. */
  key: string
  group: ItemGroupRow | null
  items: readonly TItem[]
}

/**
 * The target's items as sections, newest first, or null where there is nothing
 * to section.
 *
 * Null rather than one section holding everything: a movie's editions are not
 * a run divided into parts, and a lone heading with a collapse control over a
 * single row is furniture. Items the media type placed in no division are
 * carried in a trailing section rather than dropped, because an item with no
 * section is still an item a person has to act on.
 */
export function sectionsOf<TItem extends { group: ItemGroupRow | null }>(
  items: readonly TItem[],
): readonly ItemSection<TItem>[] | null {
  if (!items.some((item) => item.group !== null)) return null
  const sections = new Map<string, ItemSection<TItem> & { items: TItem[] }>()
  for (const item of items) {
    const key = item.group === null ? '' : item.group.key
    const section = sections.get(key)
    if (section === undefined) sections.set(key, { group: item.group, items: [item], key })
    else section.items.push(item)
  }
  // The media type's own order, read from its end as Sonarr lists seasons: what
  // a person comes for is the part airing now. The undivided items come last.
  return [...sections.values()].sort((left, right) => {
    if (left.group === null) return right.group === null ? 0 : 1
    if (right.group === null) return -1
    return right.group.order - left.group.order || left.key.localeCompare(right.key)
  })
}

/** Each section's items, or each item where nothing is divided. */
function partsOf(detail: TargetDetail): readonly (readonly ItemRow[])[] {
  return (
    sectionsOf(detail.items)?.map((section) => section.items) ?? detail.items.map((item) => [item])
  )
}

/**
 * What a search right after adding a title asks for: only what is out and
 * missing, as Sonarr's and Radarr's search on add does.
 */
export function missingParts(detail: TargetDetail): readonly (readonly string[])[] {
  return partsOf(detail)
    .map((part) => part.filter((item) => isMissing(detail, item)).map((item) => item.key))
    .filter((items) => items.length > 0)
}

/**
 * What a title-wide search asks for: the monitored items, one search per
 * section, as Sonarr searches a series season by season. Items in no
 * section, as a film's editions, are searched one by one.
 *
 * Not one search over all of them: a search settles on one release. A part
 * something is already searching is left out.
 */
export function searchParts(
  detail: TargetDetail,
  operations: readonly SearchOperation[],
): readonly (readonly string[])[] {
  return partsOf(detail)
    .map((part) => part.filter((item) => item.monitored !== false).map((item) => item.key))
    .filter(
      (items) =>
        items.length > 0 &&
        !operations.some((operation) => operationOverlaps(operation, detail.target, items)),
    )
}

/** The same for what Wanted lists of one title: its items, section by section. */
export function wantedParts(
  items: readonly WantedRow[],
  operations: readonly SearchOperation[],
): readonly (readonly string[])[] {
  const parts = sectionsOf(items)?.map((section) => section.items) ?? items.map((item) => [item])
  return parts
    .map((part) => ({ items: part.map((item) => item.item), target: part[0]?.target ?? '' }))
    .filter(
      (part) =>
        !operations.some((operation) => operationOverlaps(operation, part.target, part.items)),
    )
    .map((part) => part.items)
}

/** Whether some of the files that make the item up are gone. */
export function isIncomplete(item: ItemRow): boolean {
  return item.file?.incomplete === true
}

/** Whether a file is wanted for it now: out, watched, and not here. */
export function isMissing(detail: TargetDetail, item: ItemRow): boolean {
  return item.file === null && !item.unreleased && detail.monitored && item.monitored !== false
}
