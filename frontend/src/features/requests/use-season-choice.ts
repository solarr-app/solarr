import { useState } from 'react'

import type { OwnRequest, RequestablePart, RequestableTitle } from '../../api/reads'
import { isCompleteHolding } from './request-status'
import type { TitleRequest } from './title-request'

export type SeasonChoice = {
  /** The reader's own request for a season, by its key. */
  requestedByPart: ReadonlyMap<string, OwnRequest>
  /** Seasons individually refused by the host for this held title. */
  refusedParts: ReadonlySet<string>
  /** Seasons there is still something to ask for or add of. */
  open: readonly RequestablePart[]
  /** Whether any of them may be chosen right now. */
  canChoose: boolean
  /** Whether background resolution refetch is disabling season controls in place. */
  isRefreshing: boolean
  /** What the reader picked, in the order of the seasons. */
  chosen: readonly RequestablePart[]
  /** What the button asks for: the pick, or the only season there is. */
  due: readonly RequestablePart[]
  /** More than is left this week. */
  isOverLimit: boolean
  toggle: (key: string, isChosen: boolean) => void
  chooseAll: () => void
  clear: () => void
  submit: () => void
}

/** Which seasons to ask for. Looking at a season is something else, and chooses nothing. */
export function useSeasonChoice(title: RequestableTitle, request: TitleRequest): SeasonChoice {
  const [picked, setPicked] = useState<readonly string[]>([])
  const requestedByPart = new Map<string, OwnRequest>()
  for (const row of request.activeRequests) {
    if (row.part !== null) requestedByPart.set(row.part, row)
  }
  const open = (title.parts ?? []).filter(
    (part) =>
      !requestedByPart.has(part.key) &&
      !isCompleteHolding(part.holding) &&
      !request.refusedParts.has(part.key),
  )
  const canChoose = title.requestable && request.canChooseSeasons && open.length > 0
  const chosen = canChoose ? open.filter((part) => picked.includes(part.key)) : []
  const due = chosen.length === 0 && canChoose && open.length === 1 ? open : chosen
  const clear = () => setPicked([])
  const isRefreshing = request.isOperator && request.isResolutionRefreshing
  return {
    canChoose,
    chooseAll: () => setPicked(open.map((part) => part.key)),
    chosen,
    clear,
    due,
    isOverLimit: request.left !== null && due.length > request.left,
    isRefreshing,
    open,
    refusedParts: request.refusedParts,
    requestedByPart,
    submit: () => {
      if (!request.canSubmit) return
      request.submit(
        due.map((part) => part.key),
        clear,
      )
    },
    toggle: (key, isChosen) =>
      setPicked((before) => (isChosen ? [...before, key] : before.filter((one) => one !== key))),
  }
}
