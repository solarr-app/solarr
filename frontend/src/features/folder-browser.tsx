import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'

import { directoriesQuery } from '../api/queries'
import { useTranslate } from '../i18n/i18n-context'
import { Button, Icon, ModalDialog, TextField } from '../ui'
import { ReadState } from './read-state'

export function FolderBrowser({
  description,
  initialPath,
  onClose,
  onSelect,
  requireWritable = true,
}: Readonly<{
  /** Why this folder is being chosen; defaults to choosing library storage. */
  description?: string
  initialPath: string | undefined
  onClose: () => void
  onSelect: (path: string) => void
  /** A folder media is read from, rather than stored in, need not be writable. */
  requireWritable?: boolean
}>) {
  const t = useTranslate()
  const [path, setPath] = useState(initialPath)
  const [address, setAddress] = useState(initialPath)
  const [filter, setFilter] = useState('')
  const [editing, setEditing] = useState(false)
  const locationRef = useRef<HTMLElement>(null)
  const enterPathRef = useRef<HTMLButtonElement>(null)
  const focusAfterNavigation = useRef(false)
  const query = useQuery(directoriesQuery(path))
  const hasUnopenedAddress = editing && address !== path
  useEffect(() => {
    if (!focusAfterNavigation.current || query.isFetching || editing) return
    const destination = query.isError ? enterPathRef.current : locationRef.current
    if (destination) {
      destination.focus()
      focusAfterNavigation.current = false
    }
  }, [query.data, query.isFetching, query.isError, editing])
  function navigate(next: string | undefined) {
    focusAfterNavigation.current = true
    setPath(next)
    setAddress(next)
    setFilter('')
    setEditing(false)
  }

  return (
    <ModalDialog
      description={description ?? t('folderBrowser.description')}
      isOpen
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
      title={t('folderBrowser.title')}
    >
      <div className="grid min-w-0 gap-4">
        <div className="flex justify-end">
          <Button
            ref={enterPathRef}
            variant="ghost"
            onPress={() => {
              setAddress(path)
              setEditing(!editing)
            }}
          >
            {t(editing ? 'folderBrowser.back' : 'folderBrowser.enter')}
          </Button>
        </div>
        {editing ? (
          <form
            onSubmit={(event) => {
              event.preventDefault()
              const next = (address ?? query.data?.path ?? '').trim()
              if (next === path) {
                focusAfterNavigation.current = true
                void query.refetch()
                setEditing(false)
              } else navigate(next || undefined)
            }}
          >
            <TextField
              autoFocus
              action={<Button type="submit">{t('folderBrowser.go')}</Button>}
              label={t('folderBrowser.location')}
              onChange={setAddress}
              value={address ?? query.data?.path ?? ''}
            />
          </form>
        ) : query.data ? (
          <nav
            ref={locationRef}
            tabIndex={-1}
            aria-label={t('folderBrowser.breadcrumbs')}
            className="min-w-0 rounded-sm border border-border bg-surface-sunken p-1"
          >
            <ol className="flex flex-wrap items-center gap-1">
              {folderCrumbs(query.data.path).map((crumb, index, crumbs) => (
                <li key={crumb.path} className="flex min-w-0 items-center gap-1">
                  {index > 0 ? (
                    <Icon name="chevron" className="size-4 shrink-0 text-fg-muted" />
                  ) : null}
                  {index === crumbs.length - 1 ? (
                    <span
                      aria-current="location"
                      className="break-all px-2 py-1 text-body font-medium"
                    >
                      {index === 0 ? t('folderBrowser.root') : crumb.name}
                    </span>
                  ) : (
                    <Button
                      aria-label={t('folderBrowser.open', {
                        name: index === 0 ? t('folderBrowser.root') : crumb.name,
                      })}
                      variant="ghost"
                      onPress={() => navigate(crumb.path)}
                    >
                      <span className="break-all">
                        {index === 0 ? t('folderBrowser.root') : crumb.name}
                      </span>
                    </Button>
                  )}
                </li>
              ))}
            </ol>
          </nav>
        ) : null}
        <ReadState
          data={query.data}
          error={query.error}
          isPending={query.isPending}
          onRetry={() => void query.refetch()}
          subject={t('folderBrowser.pending')}
        >
          {(listing) => {
            const folders = listing.directories.filter((folder) =>
              folder.name.toLocaleLowerCase().includes(filter.toLocaleLowerCase()),
            )
            return (
              <>
                {listing.directories.length > 0 ? (
                  <TextField
                    label={t('folderBrowser.filter')}
                    onChange={setFilter}
                    value={filter}
                  />
                ) : null}
                {folders.length > 0 ? (
                  <ul className="max-h-72 overflow-y-auto rounded-sm border border-border">
                    {folders.map((folder) => (
                      <li
                        key={folder.path}
                        className="min-w-0 border-b border-border last:border-b-0"
                      >
                        <Button
                          aria-label={t('folderBrowser.open', { name: folder.name })}
                          className="w-full justify-start text-left"
                          onPress={() => navigate(folder.path)}
                          variant="ghost"
                        >
                          <Icon name="folder" className="size-5 shrink-0 text-accent" />
                          <span className="min-w-0 flex-1 break-all">{folder.name}</span>
                          <Icon name="chevron" className="size-4 shrink-0 text-fg-muted" />
                        </Button>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-body-sm text-fg-muted">
                    {t(filter ? 'folderBrowser.noMatches' : 'folderBrowser.empty')}
                  </p>
                )}
                {listing.truncated ? (
                  <p className="text-body-sm text-fg-muted">{t('folderBrowser.truncated')}</p>
                ) : null}
                {requireWritable && !listing.writable ? (
                  <p role="status" className="text-body-sm text-fg-muted">
                    {t('folderBrowser.readonly')}
                  </p>
                ) : null}
              </>
            )
          }}
        </ReadState>
        {hasUnopenedAddress ? (
          <p role="status" className="text-body-sm text-fg-muted">
            {t('folderBrowser.unopened')}
          </p>
        ) : null}
        <div className="grid gap-3 border-t border-border pt-4">
          {query.data ? (
            <div className="grid min-w-0 gap-1">
              <span className="text-body-sm text-fg-muted">{t('folderBrowser.selection')}</span>
              <p className="break-all text-body font-medium" aria-live="polite">
                {query.data.path}
              </p>
            </div>
          ) : null}
          <div className="flex flex-wrap justify-end gap-2">
            <Button onPress={onClose}>{t('folderBrowser.cancel')}</Button>
            <Button
              isDisabled={
                hasUnopenedAddress ||
                query.data === undefined ||
                (requireWritable && !query.data.writable) ||
                query.isFetching ||
                query.isError
              }
              onPress={() => {
                if (query.data) onSelect(query.data.path)
              }}
              variant="primary"
            >
              {t('folderBrowser.select')}
            </Button>
          </div>
        </div>
      </div>
    </ModalDialog>
  )
}

/** Preserve the server's path separators, including drive and UNC roots. */
function folderCrumbs(path: string): { name: string; path: string }[] {
  const separator = path.startsWith('/') || /^[A-Za-z]:\//.test(path) ? '/' : '\\'
  const root = path.match(/^(?:[A-Za-z]:[\\/]|\\\\[^\\]+\\[^\\]+\\?|\/)/)?.[0] ?? separator
  const crumbs = [{ name: root, path: root }]
  let current = root
  for (const name of path.slice(root.length).split(separator).filter(Boolean)) {
    current = current.endsWith(separator) ? current + name : current + separator + name
    crumbs.push({ name, path: current })
  }
  return crumbs
}
