import { useState } from 'react'

/**
 * An edit of a value the host holds.
 *
 * Until it is edited it follows the host, and an edit lasts as long as the value
 * it was made from: once that is another, saved here or by somebody else, the
 * form shows the new one. A copy taken once would differ from the host then, so
 * an untouched form would offer to undo the other person's change.
 */
export function useSavedDraft<TValue extends string | number | boolean>(
  saved: TValue,
): readonly [TValue, (value: TValue) => void] {
  const [draft, setDraft] = useState({ from: saved, value: saved })
  const current = draft.from === saved ? draft : { from: saved, value: saved }
  // Dropped for good, or it would come back with the value it was made from.
  if (current !== draft) setDraft(current)
  return [current.value, (value) => setDraft({ from: saved, value })]
}
