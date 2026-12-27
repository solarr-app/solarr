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
  labels: given,
  onChange,
  selected,
  tags,
  layout = 'wrap',
}: Readonly<{
  disabled?: boolean
  /** Names worked out from every tag, where `tags` is only some of them. */
  labels?: ReadonlyMap<number, string>
  /** `column` puts one tag on a line, for a list read downwards. */
  layout?: 'wrap' | 'column'
  onChange: (ids: readonly number[]) => void
  selected: readonly number[]
  tags: readonly TagRow[]
}>) {
  const chosen = new Set(selected)
  const labels = given ?? tagChoiceLabels(tags)
  return (
    <div className={layout === 'column' ? 'grid gap-y-2' : 'flex flex-wrap gap-x-4 gap-y-2'}>
      {tags.map((tag) => (
        <Checkbox
          isDisabled={disabled}
          isSelected={chosen.has(tag.id)}
          key={tag.id}
          label={labels.get(tag.id) ?? tag.label}
          onChange={(include) =>
            onChange(include ? [...selected, tag.id] : selected.filter((id) => id !== tag.id))
          }
        />
      ))}
    </div>
  )
}
