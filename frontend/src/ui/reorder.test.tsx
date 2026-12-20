import { fireEvent, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp } from '../test/render'
import { ReorderItem, ReorderList } from './reorder'

/**
 * The reorder wrapper on its own terms.
 *
 * Nothing here knows what a quality profile is. The primitive's contract is
 * that the caller owns what the entries mean and React Aria owns the drag, and
 * that a move is reported as two indices and nothing else. That is what these
 * assert, so the contract is covered without the profile editor in the way.
 */

/** A drag payload shaped like the one a browser hands to a drop target. */
function transfer() {
  const values = new Map<string, string>()
  const items: Array<{ kind: 'string'; type: string }> & {
    add: (value: string, type: string) => void
  } = Object.assign([], {
    add(value: string, type: string) {
      values.set(type, value)
      items.push({ kind: 'string', type })
    },
  })
  return {
    dropEffect: '',
    effectAllowed: '',
    getData: (type: string) => values.get(type) ?? '',
    items,
    setData: (type: string, value: string) => {
      values.set(type, value)
    },
    get types() {
      return [...values.keys()]
    },
  }
}

/** Drag the entry at `from` onto the entry at `to`, as a pointer would. */
function drag(from: number, to: number): void {
  const source = screen.getByTestId(`entry-${from}`)
  const target = screen.getByTestId(`entry-${to}`)
  const dataTransfer = transfer()
  fireEvent.dragStart(source, { dataTransfer })
  fireEvent.dragOver(target, { dataTransfer })
  fireEvent.drop(target, { dataTransfer })
  fireEvent.dragEnd(source, { dataTransfer })
}

const labels = ['Bronze', 'Silver', 'Gold']

function List({ onReorder }: { onReorder: (from: number, to: number) => void }) {
  return (
    <ReorderList data-testid="entries" onReorder={onReorder}>
      {labels.map((label, index) => (
        <ReorderItem data-testid={`entry-${index}`} index={index} key={label} label={label}>
          <span>{label}</span>
          <button type="button">Move {label} up</button>
        </ReorderItem>
      ))}
    </ReorderList>
  )
}

test('a move is reported as the two indices it joins, and nothing else', async () => {
  const onReorder = vi.fn()
  const { container } = renderApp(<List onReorder={onReorder} />)

  await screen.findByTestId('entry-0')
  drag(2, 0)

  // Both ends of the move, in the order the caller declares them: the entry
  // that was picked up, then the entry it was dropped onto. A primitive that
  // reported only one of them would leave the caller guessing at the other.
  expect(onReorder).toHaveBeenCalledExactlyOnceWith(2, 0)
  await expectNoAccessibilityViolations(container)
})

test('an entry dropped on itself is not a move', async () => {
  const onReorder = vi.fn()
  renderApp(<List onReorder={onReorder} />)

  await screen.findByTestId('entry-1')
  drag(1, 1)

  // Offering a move that changes nothing is worse than offering none: it reads
  // as though something happened. The primitive refuses it rather than
  // reporting (1, 1) and leaving every caller to filter it out.
  expect(onReorder).not.toHaveBeenCalled()
})

test('the drag adds nothing to the tab order', async () => {
  const user = userEvent.setup()
  renderApp(<List onReorder={vi.fn()} />)

  await screen.findByTestId('entry-0')

  // The caller's own controls are the keyboard path. Tabbing walks them and
  // reaches no entry, because `dragButtonProps` is deliberately unwired: a
  // grip only a pointer can use should not be something a keyboard has to
  // walk past. This is the test that fails if someone later wires the
  // accessible drag mode in and silently adds a second keyboard route.
  for (const label of labels) {
    await user.tab()
    expect(document.activeElement).toBe(screen.getByRole('button', { name: `Move ${label} up` }))
  }

  for (const index of labels.keys()) {
    const entry = screen.getByTestId(`entry-${index}`)
    expect(entry).not.toHaveAttribute('tabindex')
    expect(entry).not.toBe(document.activeElement)
  }
})
