import { fireEvent, screen, waitFor } from '@testing-library/react'
import { useState } from 'react'
import { expect, test, vi } from 'vite-plus/test'

import { setMedia } from '../test/media'
import { renderApp } from '../test/render'
import { BottomSheet } from './bottom-sheet'
import { ConfirmAction } from './confirm'

const confirmed = vi.fn()

function Sheet({ staysOpen = false }: Readonly<{ staysOpen?: boolean }>) {
  const [isOpen, setIsOpen] = useState(true)
  return (
    <BottomSheet
      isOpen={isOpen}
      onOpenChange={(open) => setIsOpen(staysOpen || open)}
      title="Filters"
    >
      <div data-testid="content">Content</div>
    </BottomSheet>
  )
}

/** Moves one finger down the screen by each step. */
function pull(on: Element, steps: readonly number[], across = 0) {
  fireEvent.touchStart(on, { touches: [{ clientX: 100, clientY: 100 }] })
  const kept = steps.map((down) =>
    fireEvent.touchMove(on, { touches: [{ clientX: 100 + across, clientY: 100 + down }] }),
  )
  const sheet = screen.getByRole('dialog').parentElement as HTMLElement
  const drawn = sheet.style.translate
  return { drawn, isScrollLeftToBrowser: kept.every(Boolean), sheet }
}

test('a sheet pulled far enough follows the finger and closes', async () => {
  renderApp(<Sheet />)
  vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(600)
  const content = await screen.findByTestId('content')
  const { drawn, isScrollLeftToBrowser } = pull(content, [20, 90, 180])
  expect(drawn).toBe('0px 180px')
  expect(isScrollLeftToBrowser).toBe(false)
  fireEvent.touchEnd(content, { touches: [] })
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  vi.restoreAllMocks()
})

test('a pull takes the pointer off the button it began on, and gives it back', async () => {
  renderApp(<Sheet />)
  const content = await screen.findByTestId('content')
  const { sheet } = pull(content, [20, 40, 0])
  expect(sheet.style.pointerEvents).toBe('none')
  fireEvent.touchEnd(content, { touches: [] })
  await waitFor(() => expect(sheet.style.pointerEvents).toBe(''))
})

test('a pull ends also when what it began on has left the page', async () => {
  renderApp(<Sheet />)
  const content = await screen.findByTestId('content')
  const child = document.createElement('p')
  content.append(child)
  const { sheet } = pull(child, [20, 180])
  child.remove()
  fireEvent.touchMove(child, { touches: [{ clientX: 100, clientY: 100 }] })
  fireEvent.touchEnd(child, { touches: [] })
  expect(sheet.style.translate).toBe('')
  expect(screen.getByRole('dialog')).toBeVisible()
})

test('pushed back up before it is let go, a sheet stays', async () => {
  renderApp(<Sheet />)
  const content = await screen.findByTestId('content')
  const { sheet } = pull(content, [20, 180, 0])
  fireEvent.touchEnd(content, { touches: [] })
  expect(screen.getByRole('dialog')).toBeVisible()
  expect(sheet.style.translate).toBe('')
})

test.each([
  ['content scrolled down', 120, 0],
  ['a sideways swipe', 0, 200],
])('%s is left to the browser', async (_, scrollTop, across) => {
  renderApp(<Sheet />)
  const content = await screen.findByTestId('content')
  ;(content.parentElement as HTMLElement).scrollTop = scrollTop
  const { drawn, isScrollLeftToBrowser } = pull(content, [20, 180], across)
  expect(drawn).toBe('')
  expect(isScrollLeftToBrowser).toBe(true)
  fireEvent.touchEnd(content, { touches: [] })
  expect(screen.getByRole('dialog')).toBeVisible()
})

test('a sheet its opener keeps open comes back', async () => {
  renderApp(<Sheet staysOpen />)
  const content = await screen.findByTestId('content')
  const { sheet } = pull(content, [20, 180])
  fireEvent.touchEnd(content, { touches: [] })
  expect(sheet.style.translate).toBe('0px 100%')
  await waitFor(() => expect(sheet.style.translate).toBe(''))
  expect(screen.getByRole('dialog')).toBeVisible()
})

test('pulling a confirmation down cancels it, and centred on a wide screen it is not pulled', async () => {
  const question = (
    <ConfirmAction
      confirmLabel="Remove it"
      label="Remove"
      onConfirm={confirmed}
      question="Remove?"
      tone="critical"
    />
  )
  const { unmount } = renderApp(question)
  fireEvent.click(await screen.findByRole('button', { name: 'Remove' }))
  const cancel = await screen.findByRole('button', { name: 'Cancel' })
  pull(cancel, [20, 180])
  fireEvent.touchEnd(cancel, { touches: [] })
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(confirmed).not.toHaveBeenCalled()
  unmount()

  setMedia({ '(min-width: 40rem)': true })
  renderApp(question)
  fireEvent.click(await screen.findByRole('button', { name: 'Remove' }))
  expect(pull(await screen.findByRole('button', { name: 'Cancel' }), [20, 180]).drawn).toBe('')
})
