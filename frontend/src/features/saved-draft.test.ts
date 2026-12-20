import { act, renderHook } from '@testing-library/react'
import { expect, test } from 'vite-plus/test'

import { useSavedDraft } from './saved-draft'

test('a form follows the host until it is edited, and drops an edit of a value since replaced', () => {
  const { rerender, result } = renderHook(({ saved }) => useSavedDraft(saved), {
    initialProps: { saved: false },
  })
  // Changed by somebody else: an untouched form has nothing to save.
  rerender({ saved: true })
  expect(result.current[0]).toBe(true)

  act(() => result.current[1](false))
  expect(result.current[0]).toBe(false)
  rerender({ saved: true })
  expect(result.current[0]).toBe(false)

  // Saved, then set back elsewhere: the old edit does not come back with it.
  rerender({ saved: false })
  rerender({ saved: true })
  expect(result.current[0]).toBe(true)
})
