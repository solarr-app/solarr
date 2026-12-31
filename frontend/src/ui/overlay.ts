/** The dimmed backdrop behind a dialog, drawer or sheet, fading in and out with it. */
export const scrimClass = [
  'fixed inset-0 bg-scrim transition-opacity ease-standard',
  'duration-[var(--solarr-duration-slow)]',
  'data-entering:opacity-0 data-exiting:opacity-0',
].join(' ')

/**
 * Where a dialog or sheet is placed on that backdrop: what of the screen can be
 * seen, measured from its top. A phone's toolbar and keyboard cover the foot of
 * the backdrop itself. React Aria sets the height on the overlay.
 */
export const visibleAreaClass = 'flex h-[var(--visual-viewport-height)] justify-center'
