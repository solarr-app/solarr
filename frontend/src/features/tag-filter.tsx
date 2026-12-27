import type { UseQueryResult } from '@tanstack/react-query'
import { useState } from 'react'

import type { TagRow } from '../api/reads'
import { useTranslate } from '../i18n/i18n-context'
import { Button, OptionsPopover, TextField } from '../ui'
import { ReadState } from './read-state'
import { TagChoices, tagChoiceLabels } from './tag-choices'

/** The most tags listed without a field to find one by name. */
const UNSEARCHED_TAGS = 10

export type TagFilterProps = {
  tags: Pick<UseQueryResult<readonly TagRow[]>, 'data' | 'error' | 'isPending'> & {
    refetch: () => unknown
  }
  selected: readonly number[]
  onChange: (ids: readonly number[]) => void
}

/**
 * The tags a list is narrowed to, behind one button.
 *
 * An account can hold dozens of tags, so they are a list the reader opens
 * rather than a chip each: the bar keeps its height however many there are,
 * and the button says what is chosen.
 */
export function TagFilter({ onChange, selected, tags }: TagFilterProps) {
  const t = useTranslate()
  // A link can name a tag this host does not have; it still has to be cleared.
  const needed = selected.length > 0 || !(tags.isPending || tags.data?.length === 0)
  // Once drawn it stays: retrying a failed read is pending again, and clearing
  // the last stale tag needs nothing more, but either would take the open list
  // away under the reader, and the focus with it.
  const [drawn, setDrawn] = useState(needed)
  if (needed && !drawn) setDrawn(true)
  if (!needed && !drawn) return null
  const only = selected.length === 1 ? selected[0] : undefined
  const name = only === undefined ? undefined : tagChoiceLabels(tags.data ?? []).get(only)
  const label =
    selected.length === 0
      ? t('library.tags')
      : name === undefined
        ? t('library.tags.count', { count: selected.length })
        : t('library.tags.one', { label: name })
  return (
    <OptionsPopover
      align="start"
      data-testid="library-tags"
      filter={{ isActive: selected.length > 0 }}
      label={label}
      title={t('library.tags.title')}
      titleHidden
    >
      <ReadState
        data={tags.data}
        error={tags.error}
        isPending={tags.isPending}
        onRetry={() => void tags.refetch()}
        subject={t('tags.pending')}
      >
        {(known) => <TagList onChange={onChange} selected={selected} tags={known} />}
      </ReadState>
      <div className="border-t border-border pt-3">
        <Button isDisabled={selected.length === 0} onPress={() => onChange([])} variant="secondary">
          {t('library.tags.clear')}
        </Button>
      </div>
    </OptionsPopover>
  )
}

/** Mounted with the panel, so each opening starts from every tag. */
function TagList({
  onChange,
  selected,
  tags,
}: Readonly<{
  onChange: (ids: readonly number[]) => void
  selected: readonly number[]
  tags: readonly TagRow[]
}>) {
  const t = useTranslate()
  const [find, setFind] = useState('')
  const labels = tagChoiceLabels(tags)
  const wanted = find.trim().toLocaleLowerCase()
  const shown = tags.filter((tag) =>
    (labels.get(tag.id) ?? tag.label).toLocaleLowerCase().includes(wanted),
  )
  return (
    <>
      {tags.length <= UNSEARCHED_TAGS ? null : (
        <TextField
          label={t('library.tags.find')}
          labelHidden
          onChange={setFind}
          placeholder={t('library.tags.find')}
          type="search"
          value={find}
          variant="search"
        />
      )}
      {shown.length === 0 && wanted !== '' ? (
        <p className="text-body-sm text-fg-muted" role="status">
          {t('library.tags.none')}
        </p>
      ) : (
        // Only the list scrolls, so finding and clearing stay in reach.
        <div className="-m-1 max-h-60 overflow-y-auto p-1">
          <TagChoices
            labels={labels}
            layout="column"
            onChange={onChange}
            selected={selected}
            tags={shown}
          />
        </div>
      )}
    </>
  )
}
