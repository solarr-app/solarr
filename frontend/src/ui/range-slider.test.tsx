import { fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { expect, test, vi } from 'vite-plus/test'

import { RangeSlider } from './range-slider'

/** A slider holding its own range, as a caller does, reporting where each move rested. */
function Harness({ onChangeEnd }: Readonly<{ onChangeEnd: (value: number[]) => void }>) {
  const [value, setValue] = useState([20, 100, 100])
  return (
    <>
      <button onClick={() => setValue([20, 100, 100])} type="button">
        Discard
      </button>
      <RangeSlider
        label="Range"
        maxValue={100}
        onChange={setValue}
        onChangeEnd={onChangeEnd}
        ringThumbs={[1]}
        thumbLabels={['Low', 'Middle', 'High']}
        value={value}
        valueText={(_, position) => String(position)}
      />
    </>
  )
}

test('a pointer dragging an end pushes the value inside the range and stops at the other end', () => {
  const ended = vi.fn()
  render(<Harness onChangeEnd={ended} />)
  const high = screen.getByRole('slider', { name: 'High Range' })
  // The input sits hidden inside the thumb, which sits on the track.
  const handle = high.parentElement?.parentElement
  const track = handle?.parentElement
  if (handle === null || handle === undefined || track === null || track === undefined)
    throw new Error('no thumb')
  // jsdom lays nothing out: a 100px track makes a pixel one position.
  vi.spyOn(track, 'getBoundingClientRect').mockReturnValue(
    DOMRect.fromRect({ height: 24, width: 100, x: 0, y: 0 }),
  )

  fireEvent.pointerDown(handle, { button: 0, clientX: 100, pointerId: 1, pointerType: 'mouse' })
  fireEvent.pointerMove(handle, { clientX: 60, pointerId: 1, pointerType: 'mouse' })
  expect(high).toHaveValue('60')
  expect(screen.getByRole('slider', { name: 'Middle Range' })).toHaveValue('60')
  // Past the low end it stops there, carrying the middle with it.
  fireEvent.pointerMove(handle, { clientX: 0, pointerId: 1, pointerType: 'mouse' })
  fireEvent.pointerUp(handle, { clientX: 0, pointerId: 1, pointerType: 'mouse' })
  expect(ended).toHaveBeenLastCalledWith([20, 20, 20])
  expect(screen.getByRole('slider', { name: 'Low Range' })).toHaveValue('20')

  // A value set on the input itself (assistive technology) is no drag or key
  // press: it comes to rest where it is set, pushing like any other move.
  fireEvent.click(screen.getByRole('button', { name: 'Discard' }))
  fireEvent.change(high, { target: { value: '50' } })
  expect(ended).toHaveBeenLastCalledWith([20, 50, 50])
  // A later press starts afresh: letting go without moving rests where it is.
  fireEvent.click(screen.getByRole('button', { name: 'Discard' }))
  fireEvent.pointerDown(handle, { button: 0, clientX: 100, pointerId: 2, pointerType: 'mouse' })
  fireEvent.pointerUp(handle, { clientX: 100, pointerId: 2, pointerType: 'mouse' })
  expect(ended).toHaveBeenLastCalledWith([20, 100, 100])
})

test('a ring on the high end is a halo below its dot, and a ring above the dots inside', () => {
  render(<Harness onChangeEnd={() => undefined} />)
  const thumb = (name: string) =>
    screen.getByRole('slider', { name: `${name} Range` }).parentElement?.parentElement
  // "The largest" sits on the maximum: a halo under the end's dot. Which
  // thumb a pointer takes is measured by the quality-sizes browser check.
  expect(thumb('Middle')).not.toHaveClass('z-10')
  fireEvent.keyDown(screen.getByRole('slider', { name: 'Middle Range' }), { key: 'Home' })
  // Inside the range it is a ring above the dots again.
  expect(thumb('Middle')).toHaveClass('z-10', 'before:inset-1')
})
