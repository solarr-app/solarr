import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { expect, test, vi } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp } from '../test/render'
import { ComboBox, type ComboBoxOption } from './combobox'

/**
 * The combobox wrapper on its own terms.
 *
 * Nothing here knows what a library is: the wrapper's contract is that the
 * caller owns the collection and the text, and that React Aria owns the
 * keyboard, the announcement and the focus path. That is what these assert.
 */

const options: readonly ComboBoxOption<string>[] = [
  { description: 'Series', id: 'tv/babylon-5', label: 'Babylon 5 (1993)' },
  { description: 'Movie', id: 'movie/arrival', label: 'Arrival (2016)' },
]

function Harness({
  onSelect = vi.fn(),
  supplied = options,
  summary,
}: Readonly<{
  onSelect?: (id: string) => void
  supplied?: readonly ComboBoxOption<string>[]
  summary?: string
}>) {
  const [text, setText] = useState('')
  return (
    <ComboBox
      description="Press / to reach this."
      emptyLabel="Nothing matches that."
      inputValue={text}
      label="Find something"
      onInputChange={setText}
      onSelect={onSelect}
      options={supplied}
      placeholder="Type here…"
      {...(summary === undefined ? {} : { resultSummary: summary })}
    />
  )
}

test('the labelled input announces results, dismisses, and selects by keyboard', async () => {
  const onSelect = vi.fn()
  const { container } = renderApp(<Harness onSelect={onSelect} summary="2 matches" />)

  const input = await screen.findByRole('combobox', { name: 'Find something' })
  expect(input).toHaveAccessibleDescription('Press / to reach this.')
  expect(input).toHaveAttribute('placeholder', 'Type here…')
  await expectNoAccessibilityViolations(container)
  await userEvent.type(input, 'a')

  const list = await screen.findByRole('listbox')
  // Every option the caller passed is shown: the wrapper never filters a
  // collection a second time.
  expect(screen.getAllByRole('option')).toHaveLength(2)
  expect(list).toHaveTextContent('Babylon 5 (1993)')
  expect(list).toHaveTextContent('Series')
  const announced = screen.getByRole('status')
  expect(announced).toHaveTextContent('2 matches')
  expect(announced.className).toContain('sr-only')

  await expectNoAccessibilityViolations(container)

  // Dismiss and reopen the same controlled input before choosing a result.
  await userEvent.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('listbox')).not.toBeInTheDocument())
  expect(input).toHaveFocus()
  await userEvent.type(input, 'a')
  await screen.findByRole('listbox')

  // The arrow keys walk the list while focus stays in the input, which is what
  // lets a screen reader read the active option without losing the text field.
  await userEvent.keyboard('{ArrowDown}')
  expect(input).toHaveFocus()
  await userEvent.keyboard('{Enter}')
  expect(onSelect).toHaveBeenCalledWith('tv/babylon-5')
})

test('an empty collection says so rather than showing an empty box', async () => {
  renderApp(<Harness supplied={[]} />)

  const input = await screen.findByRole('combobox', { name: 'Find something' })
  await userEvent.type(input, 'zzz')

  // React Aria renders the empty state inside the collection, so the message
  // is what is asserted rather than the absence of a node.
  expect(await screen.findByText('Nothing matches that.')).toBeInTheDocument()
  expect(screen.queryByText('Babylon 5 (1993)')).not.toBeInTheDocument()
})
