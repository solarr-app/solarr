import type { TagRow } from '../api/reads'
import { Checkbox } from '../ui'

export function tagChoiceLabels(tags: readonly TagRow[]): ReadonlyMap<number, string> {
  const counts = new Map<string, number>()
  for (const tag of tags) counts.set(tag.label, (counts.get(tag.label) ?? 0) + 1)
  return new Map(
    tags.map((tag) => [
      tag.id,
      (counts.get(tag.label) ?? 0) > 1 ? `${tag.label} (#${tag.id})` : tag.label,
    ]),
  )
}

export function TagChoices({
  disabled = false,
  onChange,
  selected,
  tags,
  variant = 'box',
}: Readonly<{
  disabled?: boolean
  variant?: 'box' | 'chip'
  onChange: (ids: readonly number[]) => void
  selected: readonly number[]
  tags: readonly TagRow[]
}>) {
  const chosen = new Set(selected)
  const labels = tagChoiceLabels(tags)
  return (
    <div className={variant === 'chip' ? 'contents' : 'flex flex-wrap gap-x-4 gap-y-2'}>
      {tags.map((tag) => (
        <Checkbox
          isDisabled={disabled}
          isSelected={chosen.has(tag.id)}
          key={tag.id}
          label={labels.get(tag.id) ?? tag.label}
          onChange={(include) =>
            onChange(include ? [...selected, tag.id] : selected.filter((id) => id !== tag.id))
          }
          variant={variant}
        />
      ))}
    </div>
  )
}
