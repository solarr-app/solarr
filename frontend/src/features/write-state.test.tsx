import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vite-plus/test'

import { TOAST_HOST_ID, TOAST_MS } from '../ui'
import { WriteState } from './write-state'

/**
 * A write is feedback for a control just pressed, so unlike a read's loader
 * its pending state does not wait out the loader delay.
 */
test('a pending write is drawn at once, not after the loader delay', () => {
  const { container } = render(
    <WriteState
      error={null}
      failedTitle="Search failed"
      isPending
      onDismiss={() => undefined}
      subject="the search"
    />,
  )
  expect(screen.getByRole('status')).toHaveTextContent('Loading the search…')
  expect(container.querySelector('[data-pending-shown]')).not.toBeNull()
  expect(container.querySelector('[data-indeterminate-bar]')).not.toBeNull()
})

const floating = {
  error: null,
  failedTitle: 'The titles were not removed',
  floating: true,
  isPending: false,
  subject: 'the removal',
} as const

test('a clean floating receipt passes by itself, though its page keeps redrawing', () => {
  vi.useFakeTimers()
  try {
    const onDismiss = vi.fn()
    const receipt = () => (
      <WriteState {...floating} onDismiss={() => onDismiss()} outcome={<p>2 of 2 removed.</p>} />
    )
    const { rerender } = render(receipt())
    expect(document.getElementById(TOAST_HOST_ID)).toHaveTextContent('2 of 2 removed.')
    act(() => void vi.advanceTimersByTime(TOAST_MS - 1000))
    rerender(receipt())
    expect(onDismiss).not.toHaveBeenCalled()
    act(() => void vi.advanceTimersByTime(1000))
    expect(onDismiss).toHaveBeenCalledOnce()
  } finally {
    vi.useRealTimers()
  }
})

test.each([
  ['a receipt naming a failure', { needsReading: true, outcome: <p>1 of 2 removed.</p> }],
  ['a refused write', { error: new Error('the host is busy') }],
])('%s floats until it is dismissed', async (_, props) => {
  const onDismiss = vi.fn()
  vi.useFakeTimers()
  try {
    render(<WriteState {...floating} {...props} onDismiss={onDismiss} />)
    act(() => void vi.advanceTimersByTime(TOAST_MS * 3))
    expect(onDismiss).not.toHaveBeenCalled()
  } finally {
    vi.useRealTimers()
  }
  expect(screen.queryByRole('alert') !== null).toBe('error' in props)
  await userEvent.click(screen.getByRole('button', { name: 'Dismiss' }))
  expect(onDismiss).toHaveBeenCalledOnce()
})

test('a refused save stays beside its form while its progress floats', () => {
  const save = { ...floating, errorInPlace: true, onDismiss: () => undefined }
  const { container, rerender } = render(<WriteState {...save} isPending />)
  expect(container).toBeEmptyDOMElement()
  expect(screen.getByRole('status')).toHaveTextContent('Loading the removal…')
  rerender(<WriteState {...save} error={new Error('the host is busy')} />)
  expect(container).toContainElement(screen.getByRole('alert'))
})

test('a floating refusal names what it is about', () => {
  render(
    <WriteState
      {...floating}
      about="Babylon 5"
      error={new Error('the host is busy')}
      onDismiss={() => undefined}
    />,
  )
  expect(screen.getByRole('alert')).toHaveTextContent('The titles were not removed: Babylon 5')
  expect(
    screen.getByRole('button', { name: 'Dismiss the result for Babylon 5' }),
  ).toBeInTheDocument()
})
