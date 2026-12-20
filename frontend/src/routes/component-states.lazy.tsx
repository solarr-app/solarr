import { createLazyFileRoute } from '@tanstack/react-router'
import { useState, type ReactNode } from 'react'

import { useI18n } from '../i18n/i18n-context'
import {
  Button,
  Checkbox,
  ConfirmAction,
  Drawer,
  EmptyState,
  ErrorState,
  Panel,
  PendingState,
  RadioGroup,
  Select,
  StatusPill,
  TextField,
  statusToneLabelKey,
  statusTones,
} from '../ui'

export const Route = createLazyFileRoute('/component-states')({
  component: ComponentStates,
})

/**
 * Sample data, not interface copy: a real release name is the longest unbroken
 * token the shell has to survive, and it is never translated.
 */
const longSample =
  'The.Deliberately.Overlong.Release.Name.2026.S01E01.2160p.WEB-DL.DDP5.1.Atmos.DV.HDR10Plus.H.265-SOLARRQA'

/** Fixed so the surface renders the same values on every visit. */
const sampleMoment = new Date('2026-08-24T18:30:00Z')

function Row({ children }: Readonly<{ children: ReactNode }>) {
  return <div className="flex flex-wrap items-end gap-3">{children}</div>
}

function ComponentStates() {
  const { formatDateTime, formatFileSize, formatNumber, t } = useI18n()
  const [text, setText] = useState('')
  const [choice, setChoice] = useState<'one' | 'two'>('one')
  const [checked, setChecked] = useState(false)

  return (
    <>
      <Panel
        description={t('page.componentStates.intro')}
        title={t('page.componentStates.title')}
      />

      <Panel title={t('page.componentStates.actions')}>
        <Row>
          <Button variant="primary">{t('host.connect')}</Button>
          <Button variant="secondary">{t('state.error.retry')}</Button>
          <Button variant="ghost">{t('shell.openNavigation')}</Button>
          <Button isDisabled variant="primary">
            {t('page.componentStates.disabled')}
          </Button>
          <Drawer
            closeLabel={t('shell.closeNavigation')}
            label={t('shell.primaryNavigation')}
            triggerLabel={t('shell.openNavigation')}
          >
            {() => <p className="p-4 text-body text-fg-secondary">{t('state.empty.title')}</p>}
          </Drawer>
        </Row>
        <Row>
          <Button className="max-w-xs" variant="secondary">
            {longSample}
          </Button>
        </Row>
      </Panel>

      <Panel title={t('page.componentStates.fields')}>
        <div className="grid gap-4 md:grid-cols-2">
          <TextField
            description={t('host.apiKeyHint')}
            label={t('host.apiKey')}
            onChange={setText}
            value={text}
          />
          <TextField
            defaultValue=""
            errorMessage={t('host.invalidKey')}
            isInvalid
            label={`${t('host.apiKey')} — ${t('page.componentStates.invalid')}`}
          />
          <TextField
            defaultValue=""
            isDisabled
            label={`${t('host.apiKey')} — ${t('page.componentStates.disabled')}`}
          />
          <Select
            label={t('appearance.theme')}
            onChange={setChoice}
            options={[
              { id: 'one', label: t('appearance.theme.light') },
              { id: 'two', label: longSample },
            ]}
            value={choice}
          />
          <RadioGroup
            label={t('appearance.density')}
            onChange={setChoice}
            options={[
              { label: t('appearance.density.comfortable'), value: 'one' },
              { label: t('appearance.density.compact'), value: 'two' },
            ]}
            value={choice}
          />
          <RadioGroup
            isDisabled
            label={`${t('appearance.density')} — ${t('page.componentStates.disabled')}`}
            onChange={setChoice}
            options={[{ label: t('appearance.density.comfortable'), value: 'one' }]}
            value="one"
          />
          <Checkbox isSelected={checked} label={t('target.monitoring')} onChange={setChecked} />
          <Checkbox
            isDisabled
            label={`${t('target.monitoring')} — ${t('page.componentStates.disabled')}`}
          />
        </div>
      </Panel>

      <Panel title={t('page.componentStates.confirmations')}>
        <Row>
          <ConfirmAction
            confirmLabel={t('queue.remove.confirm')}
            label={t('queue.remove')}
            onConfirm={() => setChecked(false)}
            question={t('queue.remove.question', { title: 'Babylon 5 — S01E01' })}
            tone="critical"
            triggerLabel={t('queue.remove.label', { title: 'Babylon 5 — S01E01' })}
          >
            <Checkbox
              isSelected={checked}
              label={t('queue.remove.deleteData')}
              onChange={setChecked}
            />
          </ConfirmAction>
          <ConfirmAction
            confirmLabel={t('target.remove.confirm')}
            isPending
            label={t('target.remove')}
            onConfirm={() => undefined}
            question={t('target.remove.question', { title: longSample })}
            tone="critical"
          />
        </Row>
      </Panel>

      <Panel title={t('page.componentStates.statusTones')}>
        <Row>
          {statusTones.map((tone) => (
            <StatusPill key={tone} tone={tone}>
              {t(statusToneLabelKey[tone])}
            </StatusPill>
          ))}
        </Row>
      </Panel>

      <Panel title={t('page.componentStates.states')}>
        <PendingState subject={t('host.title')} />
        <EmptyState description={t('page.componentStates.intro')} />
        <ErrorState
          description={t('host.invalidKey')}
          onRetry={() => {
            setText('')
          }}
        />
      </Panel>

      <Panel title={t('page.componentStates.formats')}>
        <ul className="grid list-none gap-1 p-0 font-mono text-body-sm text-fg-secondary">
          <li>{formatNumber(1234567.891)}</li>
          <li>{formatDateTime(sampleMoment, { dateStyle: 'medium', timeStyle: 'short' })}</li>
          <li>{formatFileSize(53_687_091_200)}</li>
        </ul>
      </Panel>

      <Panel
        description={longSample}
        title={t('page.componentStates.longStrings')}
        tone="attention"
      >
        <p className="text-body text-fg-secondary">{longSample}</p>
      </Panel>
    </>
  )
}
