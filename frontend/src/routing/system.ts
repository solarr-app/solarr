import { entryLevels, type EntryLevel } from '../api/diagnostics'
import { oneOf, optionalText, pageNumber } from './search'

/** The Events page's URL state: the diagnostic log's filters and page. */
export type SystemSearch = {
  level: EntryLevel
  component: string | undefined
  page: number
}

export const systemSearchDefaults: SystemSearch = {
  component: undefined,
  level: 'info',
  page: 1,
}

export function validateSystemSearch(search: Record<string, unknown>): SystemSearch {
  return {
    component: optionalText(search.component),
    level: oneOf(entryLevels, search.level, 'info'),
    page: pageNumber(search.page),
  }
}

/**
 * Where an address on `/system` itself belongs now that System has pages.
 *
 * Before the split, `/system` held the log and its `level`, `component` and
 * `page` parameters, so a link carrying any of them was a link to the log.
 */
export function systemLanding(
  search: Record<string, unknown>,
): '/system/events' | '/system/status' {
  return ['level', 'component', 'page'].some((name) => search[name] !== undefined)
    ? '/system/events'
    : '/system/status'
}
