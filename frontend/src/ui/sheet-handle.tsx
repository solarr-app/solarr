import { useEffect, useEffectEvent, useRef } from 'react'

/** Pulled this far, or a third of its height, a sheet closes when let go. */
const CLOSE_DISTANCE = 120
/** Flicked down at this speed, in pixels a millisecond, it closes however short the pull. */
const CLOSE_SPEED = 0.4
/** How long after a touch React Aria may still turn it into a press (80 ms). */
const PRESS_MS = 150
/** What answers a vertical drag itself. */
const ownDrag = 'textarea, input[type="range"], [role="slider"]'
/** From here up a dialog stands in the middle of the screen (`sm`), and is not pulled. */
const centredQuery = '(min-width: 40rem)'

export type SheetHandleProps = {
  onClose: () => void
  /** The sheet is a dialog, centred on wider screens: the handle and the pull end there. */
  isDialog?: boolean
}

/**
 * The bar at the top edge of what rises from the foot of the screen, and the pull
 * that closes it by touch. The whole sheet can be pulled, its content only while
 * scrolled to the top, so that scrolling back up does not close it. Pushed back
 * before it is let go, it stays. The close button, Escape and the backdrop do the
 * same without a touch screen.
 */
export function SheetHandle({ isDialog = false, onClose }: Readonly<SheetHandleProps>) {
  const handle = useRef<HTMLSpanElement>(null)
  const close = useEffectEvent(onClose)

  useEffect(() => {
    const sheet = handle.current?.closest('[role="dialog"], [role="alertdialog"]')?.parentElement
    if (sheet === null || sheet === undefined) return
    let start: Readonly<{ x: number; y: number }> | null = null
    let isPulled = false
    let last = { at: 0, y: 0 }
    let pulled = 0
    let speed = 0
    let check: ReturnType<typeof setTimeout> | undefined
    let pressable: ReturnType<typeof setTimeout> | undefined
    let touched: EventTarget | null = null

    // A touch goes on reporting to what it began on, also once that has left the page.
    const onStray = (event: Event) => {
      if (touched instanceof Node && sheet.contains(touched)) return
      if (event.type === 'touchmove') onMove(event as TouchEvent)
      else onEnd(event as TouchEvent)
    }
    const follow = (target: EventTarget | null) => {
      for (const type of ['touchmove', 'touchend', 'touchcancel']) {
        touched?.removeEventListener(type, onStray)
        target?.addEventListener(type, onStray, { passive: false })
      }
      touched = target
    }

    const letGo = () => {
      isPulled = false
      start = null
      pressable = setTimeout(() => {
        sheet.style.pointerEvents = ''
      }, PRESS_MS)
    }
    const rest = () => {
      sheet.style.transition = ''
      sheet.style.translate = ''
    }
    const onStart = (event: TouchEvent) => {
      const [touch, second] = event.touches
      follow(event.target)
      if (second !== undefined) {
        // A second finger is a pinch, not a pull.
        if (isPulled) {
          letGo()
          rest()
        }
        start = null
        return
      }
      isPulled = false
      start =
        touch === undefined ||
        sheet.hasAttribute('data-exiting') ||
        (isDialog && globalThis.matchMedia(centredQuery).matches) ||
        !(event.target instanceof Element) ||
        event.target.closest(ownDrag) !== null
          ? null
          : { x: touch.clientX, y: touch.clientY }
    }
    const onMove = (event: TouchEvent) => {
      const [touch] = event.touches
      if (start === null || touch === undefined) return
      const down = touch.clientY - start.y
      if (!isPulled) {
        const across = Math.abs(touch.clientX - start.x)
        if (down === 0 && across === 0) return
        // The first movement decides: after it, the browser is already scrolling.
        if (down <= across || !isAtTop(event.target as Element, sheet)) {
          start = null
          return
        }
        isPulled = true
        speed = 0
        last = { at: event.timeStamp, y: touch.clientY }
        sheet.style.transition = 'none'
        // The button the pull began on moves with the finger, and would take
        // letting go for a press: a pull never confirms.
        clearTimeout(pressable)
        sheet.style.pointerEvents = 'none'
      }
      event.preventDefault()
      const elapsed = event.timeStamp - last.at
      if (elapsed > 0) {
        // Evened out: the time between two touches varies with what else the page does.
        speed = 0.6 * ((touch.clientY - last.y) / elapsed) + 0.4 * speed
        last = { at: event.timeStamp, y: touch.clientY }
      }
      pulled = Math.max(0, down)
      sheet.style.translate = `0px ${pulled}px`
    }
    const onEnd = (event: TouchEvent) => {
      if (!isPulled) return
      letGo()
      // A finger that stopped before it let go is not a flick.
      const isFlick = speed > CLOSE_SPEED && event.timeStamp - last.at < 100
      const isFar = pulled > Math.min(CLOSE_DISTANCE, sheet.offsetHeight / 3)
      if (event.type === 'touchcancel' || pulled === 0 || !(isFlick || isFar)) {
        rest()
        return
      }
      sheet.style.transition = ''
      sheet.style.translate = '0px 100%'
      close()
      // Whoever opened it may keep it open.
      check = setTimeout(() => {
        if (!sheet.hasAttribute('data-exiting')) rest()
      }, 100)
    }

    sheet.addEventListener('touchstart', onStart, { passive: true })
    sheet.addEventListener('touchmove', onMove, { passive: false })
    sheet.addEventListener('touchend', onEnd)
    sheet.addEventListener('touchcancel', onEnd)
    return () => {
      clearTimeout(check)
      clearTimeout(pressable)
      follow(null)
      sheet.removeEventListener('touchstart', onStart)
      sheet.removeEventListener('touchmove', onMove)
      sheet.removeEventListener('touchend', onEnd)
      sheet.removeEventListener('touchcancel', onEnd)
    }
  }, [isDialog])

  return (
    <span
      aria-hidden="true"
      className={`mx-auto mt-2 block h-1 w-10 shrink-0 rounded-full bg-border-strong ${isDialog ? 'sm:hidden' : ''}`.trimEnd()}
      data-sheet-handle=""
      ref={handle}
    />
  )
}

/** Whether nothing between the touch and the sheet's edge has been scrolled down. */
function isAtTop(from: Element, sheet: Element): boolean {
  for (let node: Element | null = from; node !== null; node = node.parentElement) {
    if (node.scrollTop > 0) return false
    if (node === sheet) return true
  }
  return true
}
