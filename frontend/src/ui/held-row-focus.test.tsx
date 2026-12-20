import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { StrictMode, useRef, useState } from 'react'
import { expect, test } from 'vite-plus/test'

import { useHeldRowFocus } from './held-row-focus'

/** A list whose rows and notice the test removes, re-rendering the region's owner. */
function List({ initial }: Readonly<{ initial: readonly string[] }>) {
  const [rows, setRows] = useState(initial)
  const [notice, setNotice] = useState(true)
  const region = useRef<HTMLDivElement>(null)
  const held = useHeldRowFocus(region)
  return (
    <>
      <button type="button">Elsewhere</button>
      <div ref={region} {...held}>
        {/* A form's hidden twin, as React Aria renders one for a select. */}
        <div aria-hidden="true">
          <input />
        </div>
        <input aria-label="Search" />
        {notice ? (
          <button onClick={() => setNotice(false)} type="button">
            Dismiss
          </button>
        ) : null}
        <ul>
          {rows.map((row) => (
            <li data-row-key={row} key={row}>
              <a href={`#${row}`}>{row}</a>
              <span data-row-actions>
                <button
                  onClick={() => setRows((current) => current.filter((key) => key !== row))}
                  type="button"
                >
                  Remove {row}
                </button>
              </span>
            </li>
          ))}
        </ul>
        <button onClick={() => setRows((current) => current.slice(1))} type="button">
          Drop first
        </button>
      </div>
    </>
  )
}

test('a removed row hands focus to the next row’s actions, then the previous', async () => {
  const user = userEvent.setup()
  render(<List initial={['a', 'b', 'c']} />)

  await user.click(screen.getByRole('button', { name: 'Remove b' }))
  expect(screen.getByRole('button', { name: 'Remove c' })).toHaveFocus()
  await user.click(screen.getByRole('button', { name: 'Remove c' }))
  expect(screen.getByRole('button', { name: 'Remove a' })).toHaveFocus()
  await user.click(screen.getByRole('button', { name: 'Remove a' }))
  // No row left: the region's first real control, never an aria-hidden input.
  expect(screen.getByRole('textbox', { name: 'Search' })).toHaveFocus()
})

test('a vanished control outside every row lands on the region, not a row', async () => {
  const user = userEvent.setup()
  render(<List initial={['a', 'b']} />)

  await user.click(screen.getByRole('button', { name: 'Dismiss' }))
  expect(screen.getByRole('textbox', { name: 'Search' })).toHaveFocus()
})

/** A row that removes itself from its own state: the list's owner never re-renders. */
function SelfRemovingRow({ name }: Readonly<{ name: string }>) {
  const [gone, setGone] = useState(false)
  if (gone) return null
  return (
    <li data-row-key={name}>
      <span data-row-actions>
        <button onClick={() => setGone(true)} type="button">
          Hide {name}
        </button>
      </span>
    </li>
  )
}

function SelfRemovingList() {
  const region = useRef<HTMLUListElement>(null)
  const held = useHeldRowFocus(region)
  return (
    <ul ref={region} {...held}>
      {['a', 'b', 'c'].map((name) => (
        <SelfRemovingRow key={name} name={name} />
      ))}
    </ul>
  )
}

test('a row that unmounts itself still hands focus to the next row', async () => {
  // Only the row re-renders, not the region's owner.
  const user = userEvent.setup()
  render(<SelfRemovingList />)

  await user.click(screen.getByRole('button', { name: 'Hide a' }))
  await waitFor(() => expect(screen.getByRole('button', { name: 'Hide b' })).toHaveFocus())
})

test('under StrictMode’s remount, a row that unmounts itself still hands focus on', async () => {
  // The simulated unmount disconnects the observer; the remount observes again.
  const user = userEvent.setup()
  render(
    <StrictMode>
      <SelfRemovingList />
    </StrictMode>,
  )

  await user.click(screen.getByRole('button', { name: 'Hide a' }))
  await waitFor(() => expect(screen.getByRole('button', { name: 'Hide b' })).toHaveFocus())
})

test('focus moved elsewhere is not pulled back by a later removal', async () => {
  const user = userEvent.setup()
  render(<List initial={['a', 'b']} />)

  screen.getByRole('button', { name: 'Remove a' }).focus()
  await user.click(screen.getByRole('button', { name: 'Elsewhere' }))
  screen.getByRole('button', { name: 'Elsewhere' }).blur()
  // Something else removes the row the reader left; focus stays where it was.
  screen.getByRole('button', { name: 'Drop first' }).click()
  await screen.findByRole('button', { name: 'Remove b' })
  expect(document.body).toHaveFocus()
})
