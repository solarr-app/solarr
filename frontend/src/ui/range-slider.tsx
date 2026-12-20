import { useLayoutEffect, useRef } from 'react'
import { Slider, SliderThumb, SliderTrack, type SliderState } from 'react-aria-components'

export type RangeSliderProps = {
  /** What the thumbs set together; it ends each thumb's accessible name. */
  label: string
  /**
   * Each thumb's own name, which React Aria speaks before `label`: "Minimum
   * for" and a label of "WEBDL-1080p" read "Minimum for WEBDL-1080p". A whole
   * message per thumb ("Minimum for {quality}") is not possible: React Aria
   * 1.23.0 always labels a thumb by its own name followed by the slider's,
   * and a slider without a name of its own would leave its group unnamed.
   */
  thumbLabels: readonly string[]
  /** Track positions of the thumbs, lowest first; one label per thumb. */
  value: readonly number[]
  onChange: (value: number[]) => void
  /**
   * Where the thumbs came to rest: once at the end of a drag, and after each
   * keyboard step. A caller that keeps the range in state wider than one
   * slider settles it here and follows `onChange` only locally, so a drag
   * re-renders one slider rather than everything that reads the state.
   */
  onChangeEnd?: ((value: number[]) => void) | undefined
  /** The highest track position; the lowest is 0 and every step is 1. */
  maxValue: number
  /**
   * What a thumb's position means, spoken in place of the bare position. A
   * caller whose track is not linear in the value (a square-root scale) must
   * say what each position stands for.
   */
  valueText: (index: number, position: number) => string
  /**
   * Thumbs drawn as a ring rather than a dot: a value inside the range (a
   * preference) rather than one of its ends. The fill runs between the
   * first and last thumbs either way.
   */
  ringThumbs?: readonly number[] | undefined
  isDisabled?: boolean | undefined
}

// A dot's hit area is 24px (DESIGN.md touch targets); the visible thumb is
// the 16px dot drawn inside it, so the track reads thin and quiet.
const thumbClass = [
  'top-1/2 rounded-full outline-hidden',
  'before:absolute before:rounded-full before:shadow-raised',
  'before:transition-shadow before:duration-[var(--solarr-duration-fast)] before:ease-standard',
  'data-hovered:before:ring-4 data-hovered:before:ring-accent/20',
  'data-dragging:before:bg-accent-pressed data-dragging:before:ring-4 data-dragging:before:ring-accent/30',
  'data-focus-visible:before:outline-2 data-focus-visible:before:outline-offset-2 data-focus-visible:before:outline-accent',
].join(' ')

// An end of the range: a filled dot. A value inside it: a ring on the fill,
// drawn above the minimum so a pointer can still take it there. Where it
// shares the maximum's position (a preference of "the largest") it widens
// into a halo below the maximum's dot: the dot's 24px takes the maximum, and
// lowering it carries the ring along, while the halo is its own 32px
// ring, so a pointer on the part showing past the dot takes the preference. Every dot is
// drawn above the halo, so a minimum near the maximum
// stays visible and takes its own pointer. The keyboard reaches every thumb
// regardless.
const dotClass =
  'before:inset-1 before:bg-accent before:border-2 before:border-surface-raised data-disabled:before:bg-fg-muted'
const ringClass =
  'before:bg-surface-raised before:border-4 before:border-accent data-disabled:before:border-fg-muted'

/**
 * Thumbs on one track, for a range with a low and a high end and, between
 * them, any values that must stay inside it (a preferred size).
 *
 * React Aria owns the interaction: each thumb is a focusable range input,
 * the arrow keys move it a step, Page Up/Down a tenth of the track and
 * Home/End to its limit. The two ends never pass each other; a value inside
 * stops at the ends, and an end moved onto it pushes it along, so
 * the range narrows in one move whatever the preference. The track is in
 * positions; the caller maps them to values, which is how a non-linear
 * scale stays exact at both ends.
 */
export function RangeSlider({
  isDisabled,
  label,
  maxValue,
  onChange,
  onChangeEnd,
  ringThumbs,
  thumbLabels,
  value,
  valueText,
}: RangeSliderProps) {
  const gesture = useRef<Gesture>({ held: new Set(), moved: null })
  return (
    <Slider
      aria-label={label}
      className="w-full min-w-0"
      isDisabled={isDisabled ?? false}
      maxValue={maxValue}
      minValue={0}
      onChangeEnd={(next) => {
        const end = gesture.current.moved ?? (Array.isArray(next) ? next : null)
        gesture.current.moved = null
        if (end !== null && end.length === value.length) onChangeEnd?.([...end])
      }}
      step={1}
      value={[...value]}
    >
      <SliderTrack className="relative h-6 w-full">
        {({ state }) => (
          <>
            {pushEnds(state, maxValue, gesture.current, onChange, onChangeEnd)}
            <div className="absolute inset-x-0 top-1/2 h-1 -translate-y-1/2 rounded-full bg-border-strong" />
            <div
              className="absolute top-1/2 h-1 -translate-y-1/2 rounded-full bg-accent data-disabled:bg-fg-muted"
              data-disabled={isDisabled || undefined}
              style={{
                left: `${state.getThumbPercent(0) * 100}%`,
                width: `${(state.getThumbPercent(value.length - 1) - state.getThumbPercent(0)) * 100}%`,
              }}
            />
            {value.map((_, index) => (
              <Thumb
                index={index}
                ring={
                  !(ringThumbs?.includes(index) ?? false)
                    ? undefined
                    : value[index] === value[value.length - 1]
                      ? 'below'
                      : 'above'
                }
                key={index}
                label={thumbLabels[index] ?? label}
                text={valueText(index, state.getThumbValue(index))}
              />
            ))}
          </>
        )}
      </SliderTrack>
    </Slider>
  )
}

/**
 * Lets an end thumb push the values inside the range instead of stopping at
 * them. React Aria 1.23.0 stops every thumb at its neighbours and
 * offers no option for pushing, so the moves its thumbs and track make
 * through the state are replaced on that state itself: thumbs and track find
 * their shared data by the state object, so a copy would not reach them.
 * Each move goes straight to `onChange`, as the slider is controlled, and is
 * kept in `moved`: React Aria's own record of the values is then stale, so
 * the end of a move reports `moved` instead, and a move made before the
 * previous one rendered builds on it. A value set on the input itself (by
 * assistive technology) is no drag or key press, so it ends where it is
 * made. Revisit when upgrading React Aria.
 */
const patched = new WeakSet<SliderState>()

type Gesture = {
  /** Thumbs being dragged or stepped by a key right now. */
  held: Set<number>
  /** What the thumbs last asked for in this drag or key press. */
  moved: number[] | null
}

function pushEnds(
  state: SliderState,
  maxValue: number,
  gesture: Gesture,
  onChange: (next: number[]) => void,
  onChangeEnd: ((next: number[]) => void) | undefined,
) {
  const values = () => gesture.moved ?? state.values
  const last = state.values.length - 1
  const lowest = (index: number) =>
    index === 0 ? 0 : index === last ? (values()[0] ?? 0) : (values()[index - 1] ?? 0)
  const highest = (index: number) =>
    index === last
      ? maxValue
      : index === 0
        ? (values()[last] ?? maxValue)
        : (values()[index + 1] ?? maxValue)
  const move = (index: number, position: number) => {
    if (state.isDisabled) return
    const before = values()
    const to = Math.min(Math.max(Math.round(position), lowest(index)), highest(index))
    const next = before.map((at, other) => {
      if (other === index) return to
      if (index === 0) return Math.max(at, to)
      if (index === last) return Math.min(at, to)
      return at
    })
    if (next.every((at, other) => at === before[other])) return
    onChange(next)
    if (gesture.held.size === 0) {
      gesture.moved = null
      onChangeEnd?.(next)
    } else gesture.moved = next
  }
  const step = (index: number, by: number) => move(index, (values()[index] ?? 0) + by)
  // The track re-renders on its own (hover) with the same state; wrap once.
  if (!patched.has(state)) {
    patched.add(state)
    const drag = state.setThumbDragging.bind(state)
    state.setThumbDragging = (index, dragging) => {
      if (dragging) {
        if (gesture.held.size === 0) gesture.moved = null
        gesture.held.add(index)
      } else gesture.held.delete(index)
      drag(index, dragging)
    }
  }
  state.getThumbMinValue = lowest
  state.getThumbMaxValue = highest
  state.setThumbValue = move
  state.setThumbPercent = (index, percent) => move(index, state.getPercentValue(percent))
  state.incrementThumb = (index, size = 1) => step(index, Math.max(size, state.step))
  state.decrementThumb = (index, size = 1) => step(index, -Math.max(size, state.step))
  return null
}

function Thumb({
  index,
  label,
  ring,
  text,
}: Readonly<{ index: number; label: string; ring: 'above' | 'below' | undefined; text: string }>) {
  const input = useRef<HTMLInputElement>(null)
  // React Aria speaks the bare track position and offers no way to replace
  // it: in react-aria-components 1.23.0 `SliderThumb` takes no
  // `aria-valuetext` or value-label prop, and `Slider` overwrites any
  // `numberFormatter` with one built from `formatOptions`. So the meaning is
  // written onto the input after every render (React only rewrites the
  // attribute when the position changes, which re-runs this). Revisit when
  // upgrading React Aria.
  useLayoutEffect(() => {
    input.current?.setAttribute('aria-valuetext', text)
  })
  return (
    <SliderThumb
      aria-label={label}
      className={`${thumbClass} ${
        ring === undefined
          ? `z-[1] size-6 ${dotClass}`
          : `${ringClass} ${ring === 'above' ? 'z-10 size-6 before:inset-1' : 'size-8 before:inset-0'}`
      }`}
      index={index}
      inputRef={input}
    />
  )
}
