export type IconName =
  | 'check'
  | 'folder'
  | 'chevron'
  | 'chevron-down'
  | 'sort'
  | 'filter'
  | 'add'
  | 'bookmark'
  | 'block'
  | 'calendar'
  | 'close'
  | 'history'
  | 'library'
  | 'queue'
  | 'search'
  | 'settings'
  | 'wanted'
  | 'sidebar'
  | 'appearance'
  | 'pulse'
  | 'account'
  | 'more'
  | 'import'
  | 'retry'
  | 'remove'
  | 'cleanup'
  | 'compass'
  | 'server'
  | 'edit'
  | 'copy'
  | 'key'
  | 'arrow-up'
  | 'arrow-down'
  | 'merge'
  | 'split'
  | 'info'
  | 'pause'
  | 'play'
  | 'external-link'
  | 'movie'
  | 'tv'
  | 'audiobook'

export type IconProps = {
  name: IconName
  className?: string
  filled?: boolean
}

const paths: Record<IconName, string> = {
  check: 'm5 12 4 4L19 6',
  folder: 'M3 7V5h6l2 2h10v13H3V7Z',
  chevron: 'm9 5 7 7-7 7',
  'chevron-down': 'm6 9 6 6 6-6',
  filter: 'M4 6h16M7 12h10M10 18h4',
  sort: 'M8 4v16m0 0-3.5-3.5M8 20l3.5-3.5M16 20V4m0 0-3.5 3.5M16 4l3.5 3.5',
  add: 'M12 5v14M5 12h14',
  block: 'M5.64 5.64l12.72 12.72M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z',
  bookmark: 'M7 4.75A1.75 1.75 0 0 1 8.75 3h6.5A1.75 1.75 0 0 1 17 4.75V21l-5-3.25L7 21V4.75Z',
  calendar:
    'M6 3v3m12-3v3M4 9h16M5.5 5h13A1.5 1.5 0 0 1 20 6.5v12a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 18.5v-12A1.5 1.5 0 0 1 5.5 5Z',
  close: 'm6 6 12 12M18 6 6 18',
  history: 'M4.75 8.5A8 8 0 1 1 4 12m.75-3.5H2m2.75 0V5M12 7.5V12l3 2',
  library: 'M5 4h14v16H5V4Zm4 0v16m6-16v16',
  queue: 'M5 6h14M5 12h14M5 18h9m4 0h1',
  search: 'm20 20-4.4-4.4m2.4-5.1a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0Z',
  settings:
    'M12 8.25A3.75 3.75 0 1 1 12 15.75 3.75 3.75 0 0 1 12 8.25Zm0-5.25 1.2 2.1 2.4.55 2.05-1.3 2 2-1.3 2.05.55 2.4L21 12l-2.1 1.2-.55 2.4 1.3 2.05-2 2-2.05-1.3-2.4.55L12 21l-1.2-2.1-2.4-.55-2.05 1.3-2-2 1.3-2.05-.55-2.4L3 12l2.1-1.2.55-2.4-1.3-2.05 2-2 2.05 1.3 2.4-.55L12 3Z',
  sidebar: 'M4.5 4.5h15v15h-15v-15ZM9.5 4.5v15',
  pulse: 'M3 12h4l2.5-6 5 12 2.5-6h4',
  appearance: 'M12 3a9 9 0 1 1 0 18 9 9 0 0 1 0-18Zm0 0v18m0-13.5h4.5M12 12h6.75M12 16.5h4.5',
  account: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-7 8a7 7 0 0 1 14 0',
  wanted: 'M12 21s7-3.8 7-10.2A4.3 4.3 0 0 0 12 7.5a4.3 4.3 0 0 0-7 3.3C5 17.2 12 21 12 21Z',
  // Three dots, drawn as rings so the default stroke gives them weight.
  more: 'M12 6.25a.75.75 0 1 0 0-1.5.75.75 0 0 0 0 1.5Zm0 6.5a.75.75 0 1 0 0-1.5.75.75 0 0 0 0 1.5Zm0 6.5a.75.75 0 1 0 0-1.5.75.75 0 0 0 0 1.5Z',
  import: 'M12 4v11m0 0-4-4m4 4 4-4M5 19.5h14',
  retry: 'M19.5 12a7.5 7.5 0 1 1-2.2-5.3l2.2 2.2m0-4.4v4.4h-4.4',
  remove: 'M4.5 7h15M10 4h4M6.5 7l.9 13h9.2l.9-13M10 11v5.5m4-5.5v5.5',
  // A brush: its handle, then its head.
  cleanup: 'm20 4-7 7m-3.5-3 6.5 6.5M9.5 8 4 16.5 7.5 20 16 14.5M7 13.5l3.5 3.5',
  compass: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm3.5-12.5-2 5-5 2 2-5 5-2Z',
  server: 'M4 4.5h16v6H4v-6Zm0 9h16v6H4v-6ZM7.5 7.5h.01M7.5 16.5h.01',
  edit: 'M4 20h4L19 9l-4-4L4 16v4Zm9-13 4 4',
  copy: 'M9 9h11v11H9V9Zm-5 6V4h11',
  key: 'M12 12h8.5m-3 0v3m-3-3v2M12 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z',
  'arrow-up': 'M12 19V5m0 0-6 6m6-6 6 6',
  'arrow-down': 'M12 5v14m0 0-6-6m6 6 6-6',
  merge: 'M6 4v4a4 4 0 0 0 4 4h4a4 4 0 0 1 4 4v4M6 20v-4a4 4 0 0 1 4-4',
  info: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm0-10v5.5m0-8.75v.01',
  pause: 'M8.5 6v12M15.5 6v12',
  play: 'M8 5.5v13l10.5-6.5L8 5.5Z',
  'external-link': 'M14 5h5v5m0-5-8 8M10 7H7a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2v-3',
  movie:
    'M4 4h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Zm3 0v16M17 4v16M2 9.5h5m10 0h5M2 14.5h5m10 0h5',
  tv: 'M4 7h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2Zm13-5-5 5-5-5',
  audiobook:
    'M3 14h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-7a9 9 0 0 1 18 0v7a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3',
  split: 'M12 20v-6a4 4 0 0 0-4-4H5m7 4a4 4 0 0 1 4-4h3M12 20V4m-4 3 4-3 4 3',
}

export function Icon({ className, filled = false, name }: IconProps) {
  return (
    <svg
      aria-hidden="true"
      className={className ?? 'size-5'}
      fill={filled ? 'currentColor' : 'none'}
      viewBox="0 0 24 24"
    >
      <path
        d={paths[name]}
        stroke="currentColor"
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth="1.75"
      />
    </svg>
  )
}
