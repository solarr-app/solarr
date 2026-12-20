import { createContext, useContext, useRef, useState, type ReactNode } from 'react'
import { useDrag, useDrop } from 'react-aria-components'

/**
 * A list whose entries are dragged into a new order.
 *
 * React Aria owns the drag, which is the whole point of the primitive. Raw
 * HTML5 drag events are a browser-specific ritual — a transfer payload Firefox
 * will not start a drag without, a `preventDefault` without which the drop
 * never lands — and none of that is a thing a feature page should be reciting.
 * They are also mouse-only: HTML5 drag events do not fire for touch at all,
 * where `useDrag` speaks pointer events and does.
 *
 * The drag is deliberately not the keyboard path. `useDrag` offers an
 * accessible drag mode through `dragButtonProps`, and this leaves it unwired on
 * purpose: a caller pairs the list with ordinary controls — Solarr's profile
 * editor uses each entry's Move up and Move down menu actions — and a modal keyboard drag session competing
 * with two buttons would be a second way to do one thing, and the worse of the
 * two. So the buttons are the accessible route, the drag is a pointer shortcut
 * over the top of it, and the handle stays out of the tab order: a grip only a
 * pointer can use should not be something a keyboard has to walk past.
 *
 * What a move means is the caller's business. This reports `(from, to)` as
 * indices and knows nothing about what the list holds.
 */
export type ReorderListProps = {
  /**
   * The entry at `from` becomes the entry at `to`. Called once when dropped
   * on a different entry; a self-drop or drag that ends elsewhere reports
   * nothing.
   */
  onReorder: (from: number, to: number) => void
  children: ReactNode
  className?: string
  'data-testid'?: string
}

type ReorderContextValue = {
  dragging: number | null
  setDragging: (index: number | null) => void
  onReorder: (from: number, to: number) => void
}

const ReorderContext = createContext<ReorderContextValue | null>(null)

export function ReorderList({
  children,
  className,
  'data-testid': testId,
  onReorder,
}: ReorderListProps) {
  // Which entry is moving is list-level state: the drop target has to know
  // where the drag began, and only the list sees both ends of it.
  const [dragging, setDragging] = useState<number | null>(null)
  return (
    <ReorderContext.Provider value={{ dragging, onReorder, setDragging }}>
      <ol className={className} data-testid={testId}>
        {children}
      </ol>
    </ReorderContext.Provider>
  )
}

export type ReorderItemProps = {
  /** Position in the list, and half of what a drop reports. */
  index: number
  /**
   * What the drag carries as text, for the drop targets outside this list that
   * may receive it. Not read back on reorder: the indices are the whole move.
   */
  label: string
  children: ReactNode
  className?: string
  'data-testid'?: string
}

/**
 * One draggable entry.
 *
 * A `<li>` rather than anything richer, so a caller's row content — buttons, a
 * nested list, a select — keeps the tab order it would have had. Nothing here
 * is focusable: React Aria's accessible-drag key handlers land on the element
 * itself, and since it is never focused they never fire.
 */
export function ReorderItem({
  children,
  className,
  'data-testid': testId,
  index,
  label,
}: ReorderItemProps) {
  const list = useContext(ReorderContext)
  const ref = useRef<HTMLLIElement | null>(null)
  const { dragProps } = useDrag({
    getAllowedDropOperations: () => ['move'],
    getItems: () => [{ 'text/plain': label }],
    onDragEnd: () => list?.setDragging(null),
    onDragStart: () => list?.setDragging(index),
  })
  const { dropProps, isDropTarget } = useDrop({
    getDropOperation: () => 'move',
    onDrop: () => {
      const from = list?.dragging
      // An entry dropped on itself is not a move, and reporting it as one
      // would make every caller filter out a move that changes nothing. The
      // border already says an entry is not its own target; this is the same
      // statement in the part a caller can act on.
      if (from !== null && from !== undefined && from !== index) list?.onReorder(from, index)
      list?.setDragging(null)
    },
    ref,
  })
  // An entry is not a drop target for itself, and saying it is would offer a
  // move that does nothing.
  const isTarget = isDropTarget && list?.dragging !== index

  return (
    <li
      className={[
        className ?? '',
        // A plain border swap, with no transition: a drop indicator that
        // animates is one more thing to suppress for a reader who asked for
        // less motion, and it reads no faster than an instant one.
        isTarget ? 'border-t-2 border-accent' : 'border-t-2 border-transparent',
      ]
        .join(' ')
        .trimStart()}
      data-testid={testId}
      ref={ref}
      // Drop first, then drag: both supply an `onClick`, and the drag's is the
      // one that means something. The drop's is a Mobile Safari event-bubbling
      // shim for the accessible drag mode this list does not offer.
      {...dropProps}
      {...dragProps}
    >
      {children}
    </li>
  )
}
