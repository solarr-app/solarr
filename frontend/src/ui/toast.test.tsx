import { act, fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vite-plus/test'

import { Toast, TOAST_HOST_ID, ToastCard, ToastStack } from './toast'

test('a success toast expires without moving focus and pauses while being read', async () => {
  vi.useFakeTimers()
  try {
    render(
      <>
        <button autoFocus>Current action</button>
        <Toast message="Monitoring saved." />
      </>,
    )
    expect(screen.getByRole('button', { name: 'Current action' })).toHaveFocus()
    const status = screen.getByRole('status')
    expect(status).toHaveTextContent('Monitoring saved.')
    await act(async () => {
      vi.advanceTimersByTime(4000)
    })
    fireEvent.mouseEnter(status.parentElement!)
    await act(async () => {
      vi.advanceTimersByTime(6000)
    })
    expect(screen.getByRole('status')).toBeVisible()
    fireEvent.focus(screen.getByRole('button', { name: 'Dismiss' }))
    fireEvent.mouseLeave(status.parentElement!)
    await act(async () => {
      vi.advanceTimersByTime(6000)
    })
    expect(screen.getByRole('status')).toBeVisible()
    fireEvent.blur(screen.getByRole('button', { name: 'Dismiss' }))
    await act(async () => {
      vi.advanceTimersByTime(5000)
    })
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  } finally {
    vi.useRealTimers()
  }
})

test('a success toast can be dismissed and a fresh save gets a new toast', async () => {
  const { rerender } = render(<Toast key="first" message="Monitoring saved." />)
  await userEvent.click(screen.getByRole('button', { name: 'Dismiss' }))
  expect(screen.queryByRole('status')).not.toBeInTheDocument()
  rerender(<Toast key="second" message="Monitoring saved." />)
  expect(screen.getByRole('status')).toBeVisible()
})

test('every toast stacks in one host instead of covering another', () => {
  render(
    <>
      <Toast message="Monitoring saved." />
      <ToastStack>
        <ToastCard message="Imported The Show S01E01" onDismiss={() => undefined} />
      </ToastStack>
    </>,
  )
  const [receipt, notice] = screen.getAllByRole('status')
  const host = document.getElementById(TOAST_HOST_ID)
  expect(host).not.toBeNull()
  expect(host).toContainElement(receipt!)
  expect(host).toContainElement(notice!)
})

test('Dismiss by keyboard hands focus back to where it came from', async () => {
  const user = userEvent.setup()
  render(
    <>
      <button autoFocus>Remove</button>
      <ToastCard message="It was not removed." onDismiss={() => undefined} persistent />
    </>,
  )
  await user.tab()
  expect(screen.getByRole('button', { name: 'Dismiss' })).toHaveFocus()
  await user.keyboard('{Enter}')
  expect(screen.getByRole('button', { name: 'Remove' })).toHaveFocus()
})
