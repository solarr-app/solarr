/** The dimmed backdrop behind a dialog, drawer or sheet, fading in and out with it. */
export const scrimClass = [
  'fixed inset-0 bg-scrim transition-opacity ease-standard',
  'duration-[var(--solarr-duration-slow)]',
  'data-entering:opacity-0 data-exiting:opacity-0',
].join(' ')
