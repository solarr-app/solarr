import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { useAddTarget } from '../api/mutations'
import type { ManualImportReadingResponse } from '../api/generated/types.gen'
import { metadataSearchQuery } from '../api/queries'
import type { MetadataCandidate } from '../api/reads'
import { useTranslate } from '../i18n/i18n-context'
import { EmptyState, ModalDialog } from '../ui'
import { AddForm, AddResults, AddSearchForm } from './add-page'
import { ReadState } from './read-state'
import { titleWithYear } from './subject'

/**
 * Add the title some files belong to without leaving their review.
 *
 * The same search and the same form as the Add page, in one dialog. It never
 * offers to search for what is missing: what is missing is about to be imported.
 */
export function AddForImport({
  onAdded,
  onClose,
  reading,
}: Readonly<{
  onAdded: (title: string) => void
  onClose: () => void
  reading: ManualImportReadingResponse | null
}>) {
  const t = useTranslate()
  const [term, setTerm] = useState(reading?.title ?? '')
  const [kind, setKind] = useState<string | undefined>(undefined)
  const [chosen, setChosen] = useState<MetadataCandidate | null>(null)
  const add = useAddTarget()
  const search = useQuery({
    ...metadataSearchQuery({ kind, query: term }),
    enabled: term.length > 0,
  })
  return (
    <ModalDialog
      isOpen
      onOpenChange={(open) => {
        // Its answer is said here: a refusal would otherwise go unseen.
        if (!open && !add.isPending) onClose()
      }}
      size="lg"
      title={
        chosen === null
          ? t('import.add.title')
          : t('add.confirm', { title: titleWithYear(chosen.title, chosen.year) })
      }
    >
      {chosen === null ? (
        <div className="grid gap-4">
          <AddSearchForm
            kind={kind}
            onKind={setKind}
            onSearch={(next) => setTerm(next ?? '')}
            value={term}
          />
          {term.length === 0 ? (
            <EmptyState description={t('add.prompt.description')} title={t('add.prompt')} />
          ) : (
            <ReadState
              data={search.data}
              error={search.error}
              isPending={search.isPending}
              onRetry={() => void search.refetch()}
              subject={t('add.pending')}
            >
              {(answer) => (
                <AddResults
                  answer={answer}
                  filtered={kind !== undefined}
                  onChoose={(candidate) => {
                    add.reset()
                    setChosen(candidate)
                  }}
                  staysHere
                  term={term}
                />
              )}
            </ReadState>
          )}
        </div>
      ) : (
        <AddForm
          add={add}
          candidate={chosen}
          onAdded={() => onAdded(titleWithYear(chosen.title, chosen.year))}
          onCancel={() => setChosen(null)}
          withoutSearch
        />
      )}
    </ModalDialog>
  )
}
