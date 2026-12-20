import { useEffect, useRef } from 'react'

import { DEFAULT_PAGE_SIZE, type PagedPage, type PageSizeChoice } from '../api/queries'
import { useMediaQuery } from '../design/use-media-query'
import { useInterfacePreferences } from '../api/preferences'
import { usePageViews, useRememberPage } from '../routing/remembered'
import type { PagerSize } from '../ui/pager'
import { narrowDataQuery, narrowPageSize } from '../ui/table'

export type ResponsivePaging = {
  isNarrow: boolean
  page: number
  pageSize: number
  /** The rows-per-page choice for the pager; absent for a list that does not offer it. */
  size: PagerSize | undefined
}

/** The sizes a reader may choose, within the host's 200-row cap. */
export const pageSizeChoices: readonly PageSizeChoice[] = [10, 25, 50, 100, 200]

/**
 * Keeps a host-paged list aligned with the number of rows its layout can scan.
 *
 * A URL opened on a phone keeps its requested page. Only a live breakpoint
 * change resets to page one: page two of 50 rows and page two of 12 rows name
 * different slices, so carrying the number across an orientation change would
 * make the list jump to unrelated content.
 *
 * A list that names its `table` offers the rows per page, remembered for that
 * table on the reader's account (ADR-0068). A chosen size holds on
 * every screen; without one the layout's own size applies.
 */
export function useResponsivePaging(
  page: number,
  onPage: (page: number) => void,
  table?: PagedPage,
): ResponsivePaging {
  const isNarrow = useMediaQuery(narrowDataQuery)
  // A list with no table never reads or saves these: hooks cannot be skipped.
  const views = usePageViews()
  const chosen = table === undefined ? null : views[table].pageSize
  const remember = useRememberPage(table ?? 'queue')
  // A session with no account has nowhere to remember a size, so none is offered.
  const remembering = useInterfacePreferences() !== null
  const previous = useRef(isNarrow)
  const breakpointChanged = previous.current !== isNarrow

  useEffect(() => {
    // Read the ref again inside the effect so React's development-only repeated
    // effect setup cannot report page one twice.
    if (previous.current === isNarrow) return
    previous.current = isNarrow
    // A chosen size holds on every screen, so the slice is the same one.
    if (page !== 1 && chosen === null) onPage(1)
  }, [chosen, isNarrow, onPage, page])

  const pageSize =
    (table === undefined ? null : chosen) ?? (isNarrow ? narrowPageSize : DEFAULT_PAGE_SIZE)
  return {
    isNarrow,
    page: breakpointChanged && chosen === null ? 1 : page,
    pageSize,
    size:
      table === undefined || !remembering
        ? undefined
        : {
            choices: pageSizeChoices,
            onChange: (size) => {
              const choice = pageSizeChoices.find((one) => one === size)
              if (choice === undefined) return
              remember({ pageSize: choice }, ['pageSize'])
              // Page two of 10 rows and of 100 are different slices.
              if (page !== 1) onPage(1)
            },
            value: pageSize,
          },
  }
}
