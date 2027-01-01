import { useQuery } from '@tanstack/react-query'
import { useLocation, useNavigate } from '@tanstack/react-router'
import { useEffect, useRef, useState } from 'react'

import { candidatePosterUrl, targetPosterUrl } from '../api/artwork'
import { useAddTarget } from '../api/mutations'
import {
  isRequester,
  isSignedIn,
  libraryQuery,
  metadataSearchQuery,
  sessionQuery,
  type Permission,
} from '../api/queries'
import type { MetadataCandidate } from '../api/reads'
import {
  AddForm,
  CandidateCredits,
  CandidateExternalLink,
  useSearchAdded,
} from '../features/add-form'
import { settingsGroups, visibleSettingsGroups } from '../features/settings-sections'
import { titleWithYear } from '../features/subject'
import { kindLabel } from '../i18n/host-words'
import { useI18n } from '../i18n/i18n-context'
import {
  acquisitionSearchDefaults,
  calendarSearchDefaults,
  cleanupSearchDefaults,
  librarySearchDefaults,
  wantedSearchDefaults,
} from '../routing/state'
import { systemSearchDefaults } from '../routing/system'
import {
  Badge,
  Button,
  CommandPalette,
  Icon,
  ModalDialog,
  Poster,
  Toast,
  Tooltip,
  type CommandGroup,
  type CommandItem,
  type IconName,
} from '../ui'
import { scorePageCandidate } from './command-match'
import { sectionIcons } from './nav'
import { permittedSections, type NavigationSection } from './navigation'
import { usePermission } from './permissions'

const LIBRARY_DEBOUNCE_MS = 200
const METADATA_DEBOUNCE_MS = 400
const LIBRARY_LIMIT = 6
const PAGE_LIMIT = 6
const METADATA_LIMIT = 4

const openDialogSelector = '[role="dialog"], [role="alertdialog"], [aria-modal="true"]'

const routeKeywords: Readonly<Record<string, readonly string[]>> = {
  '/queue': ['activity', 'queue', 'downloads'],
  '/unused-downloads': ['orphaned', 'seeding', 'leftover', 'activity'],
  '/preferences': [
    'theme',
    'dark mode',
    'light mode',
    'appearance',
    'density',
    'date format',
    'start page',
    'starting page',
    'home page',
    'landing page',
  ],
  '/system/status': ['health', 'disk space', 'about', 'version'],
  '/system/events': ['logs', 'diagnostics', 'errors'],
  '/system/parse': ['parser', 'release parser', 'test release'],
  '/settings/media-management': ['naming', 'root folder', 'root folders', 'folders', 'rename'],
  '/settings/metadata-sources': [
    'tmdb',
    'tvdb',
    'tvmaze',
    'audible',
    'thexem',
    'xem',
    'scene numbering',
  ],
  '/settings/indexers': ['prowlarr', 'torznab', 'newznab'],
  '/settings/download-clients': [
    'qbittorrent',
    'sabnzbd',
    'nzbget',
    'transmission',
    'torrent',
    'usenet',
  ],
  '/settings/connect': ['notifications', 'webhooks', 'discord', 'notify'],
  '/settings/media-servers': ['jellyfin', 'plex', 'emby'],
  '/settings/requests': [
    'household',
    'requests',
    'request limits',
    'default limits',
    'quotas',
    'destinations',
    'default destinations',
    'allowances',
  ],
  '/settings/general': ['api key', 'apikey', 'host', 'audiobooks', 'optional', 'beta'],
}

function isTypingTarget(node: EventTarget | null): boolean {
  if (!(node instanceof HTMLElement)) return false
  return (
    node.isContentEditable ||
    node.tagName === 'INPUT' ||
    node.tagName === 'TEXTAREA' ||
    node.tagName === 'SELECT'
  )
}

function useCommandPaletteShortcuts(isOpen: boolean, onToggle: (next: boolean) => void) {
  const openRef = useRef(isOpen)
  openRef.current = isOpen
  const toggleRef = useRef(onToggle)
  toggleRef.current = onToggle

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.isComposing || event.defaultPrevented) return

      if ((event.metaKey || event.ctrlKey) && !event.altKey && event.key.toLowerCase() === 'k') {
        if (openRef.current) {
          event.preventDefault()
          toggleRef.current(false)
          return
        }
        if (document.querySelector(openDialogSelector) !== null) return
        event.preventDefault()
        toggleRef.current(true)
        return
      }

      if (event.key === '/' && !event.metaKey && !event.ctrlKey && !event.altKey) {
        if (isTypingTarget(event.target)) return
        if (document.querySelector(openDialogSelector) !== null) return
        event.preventDefault()
        toggleRef.current(true)
      }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [])
}

function navigateToRoute(navigate: ReturnType<typeof useNavigate>, route: string): void {
  switch (route) {
    case '/library':
      void navigate({ search: librarySearchDefaults, to: '/library' })
      break
    case '/wanted':
      void navigate({ search: wantedSearchDefaults, to: '/wanted' })
      break
    case '/calendar':
      void navigate({ search: calendarSearchDefaults(), to: '/calendar' })
      break
    case '/queue':
      void navigate({ search: acquisitionSearchDefaults, to: '/queue' })
      break
    case '/history':
      void navigate({ search: acquisitionSearchDefaults, to: '/history' })
      break
    case '/blocklist':
      void navigate({ search: { page: 1, target: undefined }, to: '/blocklist' })
      break
    case '/cleanup':
      void navigate({ search: cleanupSearchDefaults, to: '/cleanup' })
      break
    case '/import':
      void navigate({ to: '/import' })
      break
    case '/unused-downloads':
      void navigate({ to: '/unused-downloads' })
      break
    case '/preferences':
      void navigate({ to: '/preferences' })
      break
    case '/settings':
      void navigate({ to: '/settings' })
      break
    case '/system':
      void navigate({ to: '/system' })
      break
    case '/system/status':
      void navigate({ to: '/system/status' })
      break
    case '/system/events':
      void navigate({ search: systemSearchDefaults, to: '/system/events' })
      break
    case '/system/parse':
      void navigate({ to: '/system/parse' })
      break
    case '/component-states':
      void navigate({ to: '/component-states' })
      break
    case '/settings/media-management':
      void navigate({ to: '/settings/media-management' })
      break
    case '/settings/metadata-sources':
      void navigate({ to: '/settings/metadata-sources' })
      break
    case '/settings/indexers':
      void navigate({ to: '/settings/indexers' })
      break
    case '/settings/download-clients':
      void navigate({ to: '/settings/download-clients' })
      break
    case '/settings/profiles':
      void navigate({ to: '/settings/profiles' })
      break
    case '/settings/formats':
      void navigate({ to: '/settings/formats' })
      break
    case '/settings/quality-sizes':
      void navigate({ to: '/settings/quality-sizes' })
      break
    case '/settings/connect':
      void navigate({ to: '/settings/connect' })
      break
    case '/settings/media-servers':
      void navigate({ to: '/settings/media-servers' })
      break
    case '/settings/tags':
      void navigate({ to: '/settings/tags' })
      break
    case '/settings/requests':
      void navigate({ to: '/settings/requests' })
      break
    case '/settings/general':
      void navigate({ to: '/settings/general' })
      break
    case '/settings/users':
      void navigate({ to: '/settings/users' })
      break
  }
}

export type ShellCommandPaletteProps = {
  isWide: boolean
  sections: readonly NavigationSection[]
}

/**
 * Unified command palette in the shell header (`⌘K` / `/` or top-bar trigger):
 * searches the local library, filters permitted pages and Settings sections,
 * and queries metadata inline so new titles can be added without leaving the
 * current screen.
 */
export function ShellCommandPalette(props: Readonly<ShellCommandPaletteProps>) {
  const session = useQuery(sessionQuery()).data
  // Fail closed while the session is unknown or signed out, and hide it from
  // Requesters: it searches the library and links to pages they do not have.
  if (session === undefined || !isSignedIn(session) || isRequester(session)) return null
  return <Palette {...props} />
}

function Palette({ isWide, sections }: Readonly<ShellCommandPaletteProps>) {
  const { formatList, t } = useI18n()
  const navigate = useNavigate()
  const pathname = useLocation({ select: (location) => location.pathname })
  const session = useQuery(sessionQuery())
  const permissions: readonly Permission[] = session.data?.permissions ?? []
  const canManage = usePermission('library.manage')
  const canConfigure = usePermission('settings.manage')

  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [libraryTerm, setLibraryTerm] = useState('')
  const [metadataTerm, setMetadataTerm] = useState('')
  const [adding, setAdding] = useState<MetadataCandidate | null>(null)
  const [named, setNamed] = useState<MetadataCandidate | null>(null)
  const [toast, setToast] = useState<{ key: number; message: string } | null>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const returnFocusToRef = useRef<HTMLElement | null>(null)
  const [restoreOnClose, setRestoreOnClose] = useState(false)

  const add = useAddTarget()
  const searchAdded = useSearchAdded()
  if (adding !== null && adding !== named) setNamed(adding)

  const [seenPath, setSeenPath] = useState(pathname)
  if (pathname !== seenPath) {
    setSeenPath(pathname)
    setRestoreOnClose(false)
    setOpen(false)
    setText('')
    setLibraryTerm('')
    setMetadataTerm('')
  }

  const openPalette = (source?: HTMLElement | null) => {
    returnFocusToRef.current =
      source ?? (document.activeElement instanceof HTMLElement ? document.activeElement : null)
    setRestoreOnClose(false)
    setOpen(true)
  }

  const closePalette = (restoreFocus = true) => {
    setRestoreOnClose(restoreFocus)
    setOpen(false)
    setText('')
    setLibraryTerm('')
    setMetadataTerm('')
  }

  useEffect(() => {
    if (!open && restoreOnClose) {
      if (adding === null && returnFocusToRef.current?.isConnected) {
        returnFocusToRef.current.focus()
      }
      returnFocusToRef.current = null
      setRestoreOnClose(false)
    }
  }, [adding, open, restoreOnClose])

  const handleInputChange = (next: string) => {
    setText(next)
    const trimmed = next.trim()
    if (trimmed.length === 0) setLibraryTerm('')
    if (trimmed.length < 2) setMetadataTerm('')
  }

  useCommandPaletteShortcuts(open, (next) => (next ? openPalette() : closePalette(true)))

  useEffect(() => {
    if (!open) return
    const trimmed = text.trim()
    if (trimmed.length === 0) return
    const libTimer = setTimeout(() => setLibraryTerm(trimmed), LIBRARY_DEBOUNCE_MS)
    const metaTimer =
      canManage && trimmed.length >= 2
        ? setTimeout(() => setMetadataTerm(trimmed), METADATA_DEBOUNCE_MS)
        : undefined
    return () => {
      clearTimeout(libTimer)
      if (metaTimer !== undefined) clearTimeout(metaTimer)
    }
  }, [canManage, open, text])

  const library = useQuery({
    ...libraryQuery({ pageSize: LIBRARY_LIMIT, query: libraryTerm }),
    enabled: open && libraryTerm.length > 0,
  })

  const metadata = useQuery({
    ...metadataSearchQuery({ kind: undefined, query: metadataTerm }),
    enabled: open && canManage && metadataTerm.length >= 2,
  })

  const permittedNav = permittedSections(sections, permissions)
  const trimmed = text.trim()

  const quickJumpItems: CommandItem[] = permittedNav.map((section) => {
    const iconName: IconName = sectionIcons[section.id] ?? 'library'
    return {
      id: `nav:${section.id}`,
      label: t(section.labelKey),
      leading: <Icon className="size-4 text-fg-muted" name={iconName} />,
      onSelect: () => {
        closePalette(false)
        navigateToRoute(navigate, section.to)
      },
    }
  })

  const pageCandidates: {
    id: string
    label: string
    description?: string | undefined
    to: string
    icon: IconName
  }[] = [
    ...permittedNav
      .filter((section) => section.to !== '/queue')
      .map((section) => ({
        id: `page:${section.to}`,
        label: t(section.labelKey),
        to: section.to,
        icon: sectionIcons[section.id] ?? ('library' as IconName),
      })),
    { id: 'page:/queue', label: t('nav.queue'), to: '/queue', icon: 'queue' },
    { id: 'page:/history', label: t('nav.history'), to: '/history', icon: 'history' },
    { id: 'page:/blocklist', label: t('nav.blocklist'), to: '/blocklist', icon: 'block' },
    {
      id: 'page:/unused-downloads',
      label: t('nav.unusedDownloads'),
      to: '/unused-downloads',
      icon: 'queue',
    },
    {
      id: 'page:/preferences',
      label: t('page.preferences.title'),
      to: '/preferences',
      icon: 'settings',
    },
    {
      id: 'page:/system/status',
      label: t('page.system.status.title'),
      to: '/system/status',
      icon: 'server',
    },
    {
      id: 'page:/system/events',
      label: t('page.system.events.title'),
      to: '/system/events',
      icon: 'server',
    },
    {
      id: 'page:/system/parse',
      label: t('page.system.parse.title'),
      to: '/system/parse',
      icon: 'server',
    },
    ...(canConfigure
      ? visibleSettingsGroups(settingsGroups, permissions).flatMap((group) =>
          group.sections.map((section) => ({
            id: `settings:${section.to}`,
            label: t(section.titleKey),
            description: t(section.descriptionKey),
            to: section.to,
            icon: 'settings' as IconName,
          })),
        )
      : []),
  ]

  const seenRoutes = new Set<string>()
  const pageItems: CommandItem[] =
    trimmed.length === 0
      ? []
      : pageCandidates
          .flatMap((entry) => {
            if (seenRoutes.has(entry.to)) return []
            seenRoutes.add(entry.to)
            const score = scorePageCandidate(trimmed, {
              description: entry.description,
              keywords: routeKeywords[entry.to],
              label: entry.label,
              route: entry.to,
            })
            return score === null ? [] : [{ entry, score }]
          })
          .sort((a, b) => a.score - b.score)
          .slice(0, PAGE_LIMIT)
          .map(({ entry }) => ({
            id: entry.id,
            label: entry.label,
            description: entry.description,
            leading: <Icon className="size-4 text-fg-muted" name={entry.icon} />,
            onSelect: () => {
              closePalette(false)
              navigateToRoute(navigate, entry.to)
            },
          }))

  const libraryRows = open && libraryTerm.length > 0 ? (library.data?.items ?? []) : []
  const libraryItems: CommandItem[] = libraryRows.map((row) => ({
    id: `library:${row.target}`,
    label: titleWithYear(row.title, row.year),
    description: kindLabel(t, row.kind),
    leading: (
      <Poster
        alt={row.title}
        className="w-7 rounded-xs"
        size="sm"
        src={row.poster ? targetPosterUrl(row.owner, row.key) : null}
      />
    ),
    onSelect: () => {
      closePalette(false)
      void navigate({
        params: { key: row.key, owner: row.owner },
        search: librarySearchDefaults,
        to: '/library/$owner/$key',
      })
    },
  }))

  const metadataCandidates =
    open && canManage && metadataTerm.length >= 2 ? (metadata.data?.candidates ?? []) : []
  const unownedCandidates = metadataCandidates
    .filter((candidate) => candidate.held === null)
    .slice(0, METADATA_LIMIT)
  const addItems: CommandItem[] = [
    ...unownedCandidates.map((candidate) => ({
      id: `add:${candidate.kind}:${candidate.namespace}:${candidate.id}`,
      label: titleWithYear(candidate.title, candidate.year),
      // Two recordings of one book differ in who reads them.
      description:
        candidate.narrators.length === 0
          ? kindLabel(t, candidate.kind)
          : `${kindLabel(t, candidate.kind)} · ${t('add.narrators', {
              names: formatList(candidate.narrators),
            })}`,
      leading: (
        <Poster
          alt={candidate.title}
          className="w-7 rounded-xs"
          size="sm"
          src={candidate.poster ? candidatePosterUrl(candidate.namespace, candidate.id) : null}
        />
      ),
      trailing: <span className="text-label font-medium text-fg-muted">{t('add.choose')}</span>,
      onSelect: () => {
        closePalette(false)
        add.reset()
        setAdding(candidate)
        setNamed(candidate)
      },
    })),
    ...(open && canManage && metadataTerm.length >= 2 && metadataCandidates.length > 0
      ? [
          {
            id: 'add-all',
            label: t('shell.palette.seeAllAdd', { term: trimmed }),
            leading: <Icon className="size-4 text-fg-muted" name="add" />,
            onSelect: () => {
              closePalette(false)
              void navigate({ search: { kind: undefined, query: trimmed }, to: '/discover' })
            },
          } satisfies CommandItem,
        ]
      : []),
  ]

  const groups: CommandGroup[] =
    trimmed.length === 0
      ? [{ id: 'quick-jump', label: t('shell.palette.quickJump'), items: quickJumpItems }]
      : [
          // Order groups by arrival latency (instant local -> local library -> external metadata)
          // so async responses only append below what is already highlighted.
          { id: 'pages', label: t('shell.palette.pages'), items: pageItems },
          { id: 'library', label: t('shell.palette.library'), items: libraryItems },
          ...(canManage ? [{ id: 'add', label: t('shell.palette.add'), items: addItems }] : []),
        ]

  const libraryBusy = open && libraryTerm.length > 0 && library.isPending
  const metadataBusy = open && canManage && metadataTerm.length >= 2 && metadata.isPending
  const totalMatches = libraryItems.length + pageItems.length + addItems.length

  const errorMessage =
    open && libraryTerm.length > 0 && library.isError ? t('shell.searchFailed') : undefined

  const resultSummary = (() => {
    if (!open || libraryTerm.length === 0) return undefined
    if (library.isError) return t('shell.searchFailed')
    if (library.isPending) return t('shell.searchPending')
    return t('shell.searchResults', { count: totalMatches })
  })()

  const pendingNotice =
    open && canManage && metadataTerm.length >= 2
      ? metadata.isPending
        ? t('shell.palette.addPending')
        : metadata.isError
          ? t('shell.palette.addFailed')
          : undefined
      : undefined

  return (
    <>
      {isWide ? (
        <div className="min-w-0 max-w-md flex-1">
          <button
            aria-expanded={open}
            aria-haspopup="dialog"
            aria-keyshortcuts="Control+K Meta+K /"
            className="flex h-control w-full min-w-0 cursor-pointer items-center gap-2 rounded-sm border border-border-strong bg-surface px-3 text-body-sm text-fg-muted shadow-raised transition-colors ease-standard duration-[var(--solarr-duration-fast)] hover:border-border-control hover:text-fg"
            data-testid="shell-search"
            onClick={() => openPalette(triggerRef.current)}
            ref={triggerRef}
            type="button"
          >
            <Icon className="size-4 shrink-0" name="search" />
            <span className="min-w-0 flex-1 truncate text-start">
              {t('shell.searchPlaceholder')}
            </span>
            <kbd
              aria-hidden="true"
              className="hidden shrink-0 rounded-xs border border-border bg-surface-sunken px-1.5 py-0.5 font-mono text-label text-fg-muted pointer-coarse:hidden sm:inline-block"
            >
              ⌘K
            </kbd>
            <kbd
              aria-hidden="true"
              className="hidden shrink-0 rounded-xs border border-border bg-surface-sunken px-1.5 py-0.5 font-mono text-label text-fg-muted pointer-coarse:hidden sm:inline-block"
            >
              /
            </kbd>
          </button>
        </div>
      ) : (
        <Tooltip label={t('shell.search')}>
          <Button
            aria-expanded={open}
            aria-haspopup="dialog"
            aria-keyshortcuts="Control+K Meta+K /"
            aria-label={t('shell.search')}
            data-testid="shell-search"
            onPress={() => openPalette(triggerRef.current)}
            ref={triggerRef}
            shape="icon"
            variant="ghost"
          >
            <Icon name="search" />
          </Button>
        </Tooltip>
      )}

      <CommandPalette
        data-testid="shell-command-palette"
        description={t('shell.searchHint')}
        emptyLabel={libraryBusy ? t('shell.searchPending') : t('shell.searchEmpty')}
        errorMessage={errorMessage}
        footer={t('shell.palette.footer')}
        groups={groups}
        inputValue={text}
        isLoading={libraryBusy || metadataBusy}
        isOpen={open}
        label={t('shell.search')}
        onInputChange={handleInputChange}
        onOpenChange={(next) => (next ? openPalette() : closePalette(true))}
        pendingNotice={pendingNotice}
        placeholder={t('shell.searchPlaceholder')}
        resultSummary={resultSummary}
      />

      <ModalDialog
        isOpen={adding !== null}
        onOpenChange={(next) => {
          if (!next && !add.isPending) setAdding(null)
        }}
        title={t('add.confirm', {
          title: named === null ? '' : titleWithYear(named.title, named.year),
        })}
      >
        {adding === null ? null : (
          <div className="grid gap-4">
            <div className="flex items-start gap-3 rounded-md border border-border/75 bg-surface-sunken/50 p-3">
              <Poster
                alt={adding.title}
                className="w-12 shrink-0"
                size="sm"
                src={adding.poster ? candidatePosterUrl(adding.namespace, adding.id) : null}
              />
              <div className="grid min-w-0 flex-1 gap-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge>{kindLabel(t, adding.kind)}</Badge>
                  <CandidateExternalLink candidate={adding} />
                </div>
                <CandidateCredits candidate={adding} />
                {adding.overview.length === 0 ? null : (
                  <p className="line-clamp-2 text-body-sm text-fg-secondary">{adding.overview}</p>
                )}
              </div>
            </div>
            <AddForm
              add={add}
              candidate={adding}
              onAdded={(added, shouldSearch) => {
                const displayTitle = titleWithYear(adding.title, adding.year)
                setAdding(null)
                setToast({
                  key: Date.now(),
                  message: t(added.created ? 'shell.palette.added' : 'shell.palette.alreadyAdded', {
                    title: displayTitle,
                  }),
                })
                if (added.created && shouldSearch) void searchAdded(added)
                void navigate({
                  params: { key: added.key, owner: added.owner },
                  search: librarySearchDefaults,
                  to: '/library/$owner/$key',
                })
              }}
              onCancel={() => setAdding(null)}
            />
          </div>
        )}
      </ModalDialog>

      {toast === null ? null : <Toast key={toast.key} message={toast.message} />}
    </>
  )
}
