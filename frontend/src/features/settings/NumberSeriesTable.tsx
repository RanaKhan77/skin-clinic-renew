import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Card, CardHead } from '../../components/ui/Card'
import { DataTable, NameCell, RowActions, SubText } from '../../components/ui/DataTable'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Hint, Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { settingKeys, useNumberSeries, type NumberSeries } from './settingsApi'

// Number series on the Numbering tab (F-03-T04; PRD req. 9, 11; REQ-REG-002). Each series of each
// branch with its format and next number. An administrator changes the format and may raise the
// next number, never lower it: the server refuses (number_cannot_be_lowered) and its message shows.

const RESET_LABEL: Record<NumberSeries['reset_rule'], string> = {
  never: 'Never restarts',
  financial_year: 'Restarts each financial year',
}

const where = (s: NumberSeries) => s.branch_code ?? 'Whole organisation'

export function NumberSeriesTable({ canEdit }: { canEdit: boolean }) {
  const series = useNumberSeries()
  const [editing, setEditing] = useState<NumberSeries | null>(null)
  return (
    <Card aria-labelledby="number-series-title">
      <CardHead id="number-series-title" title="Number series" />
      {series.isPending ? (
        <LoadingState label="Loading number series…" />
      ) : series.isError ? (
        <ErrorState message={series.error.message} onRetry={() => void series.refetch()} />
      ) : series.data.length === 0 ? (
        <EmptyState title="No number series yet">Series appear for each branch you can see.</EmptyState>
      ) : (
        <DataTable
          label="Number series"
          rows={series.data}
          rowKey={(s) => `${s.key}:${s.branch_id ?? 'org'}`}
          columns={[
            { key: 'series', header: 'Series', cell: (s) => <NameCell name={s.label} sub={s.key} /> },
            { key: 'branch', header: 'Branch', cell: (s) => where(s) },
            { key: 'format', header: 'Format', cell: (s) => <SubText text={s.pattern} sub={`${s.padding} digits · ${RESET_LABEL[s.reset_rule]}`} /> },
            {
              key: 'next',
              header: 'Next number',
              align: 'right',
              cell: (s) => <SubText text={s.next_number} sub={s.preview} />,
            },
            ...(canEdit
              ? [
                  {
                    key: 'actions',
                    header: 'Actions',
                    hideHeader: true,
                    align: 'right' as const,
                    cell: (s: NumberSeries) => (
                      <RowActions>
                        <Button size="sm" aria-label={`Edit ${s.label} ${s.branch_code ?? ''}`.trim()} onClick={() => setEditing(s)}>
                          Edit
                        </Button>
                      </RowActions>
                    ),
                  },
                ]
              : []),
          ]}
        />
      )}
      {editing ? <SeriesForm series={editing} onClose={() => setEditing(null)} /> : null}
    </Card>
  )
}

type Field = 'pattern' | 'padding' | 'reset_rule' | 'next_number'

function SeriesForm({ series, onClose }: { series: NumberSeries; onClose: () => void }) {
  const client = useQueryClient()
  const [pattern, setPattern] = useState(series.pattern)
  const [padding, setPadding] = useState(String(series.padding))
  const [reset, setReset] = useState(series.reset_rule)
  const [next, setNext] = useState(String(series.next_number))
  const [errors, setErrors] = useState<Partial<Record<Field, string>>>({})
  const [error, setError] = useState<string | null>(null)

  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => api<NumberSeries>('/admin/number-series', { method: 'PUT', json: body }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: settingKeys.series })
      onClose()
    },
    onError: (err) => {
      if (err instanceof ApiError && err.field && ['pattern', 'padding', 'reset_rule', 'next_number'].includes(err.field))
        setErrors({ [err.field]: err.message })
      else setError(err instanceof ApiError ? err.message : String(err))
    },
  })

  const submit = () => {
    setError(null)
    const found: Partial<Record<Field, string>> = {}
    if (!pattern.trim()) found.pattern = 'Enter the format'
    if (!/^\d+$/.test(padding.trim())) found.padding = 'Enter the number of digits'
    if (!/^\d+$/.test(next.trim()) || Number(next) < 1) found.next_number = 'Enter a whole number from 1'
    setErrors(found)
    if (Object.keys(found).length > 0) return
    const raised = Number(next) !== series.next_number
    save.mutate({
      branch_id: series.branch_id,
      key: series.key,
      pattern: pattern.trim(),
      padding: Number(padding),
      reset_rule: reset,
      next_number: raised ? Number(next) : null,
      version: series.version,
    })
  }

  return (
    <SidePanel
      title={`${series.label} · ${where(series)}`}
      onClose={onClose}
      footer={
        <>
          <PanelCancel>Cancel</PanelCancel>
          <Button variant="primary" busy={save.isPending} onClick={submit}>
            Save
          </Button>
        </>
      }
    >
      <form
        noValidate
        className="grid gap-4 md:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        {error ? (
          <div className="md:col-span-2">
            <Note tone="error">{error}</Note>
          </div>
        ) : null}
        <TextField
          label="Format"
          required
          className="md:col-span-2"
          maxLength={60}
          value={pattern}
          onChange={(e) => setPattern(e.target.value)}
          hint="Use {branch} (branch code), {fy} (financial year, such as 2026-27) and {number}."
          error={errors.pattern}
        />
        <TextField label="Digits (padding)" type="number" min={0} max={12} value={padding} onChange={(e) => setPadding(e.target.value)} error={errors.padding} />
        <Select
          label="Restarts"
          value={reset}
          onChange={(e) => setReset(e.target.value as NumberSeries['reset_rule'])}
          error={errors.reset_rule}
          options={[
            { value: 'never', label: 'Never' },
            { value: 'financial_year', label: 'Each financial year' },
          ]}
        />
        <TextField
          label="Next number"
          type="number"
          min={1}
          className="md:col-span-2"
          value={next}
          onChange={(e) => setNext(e.target.value)}
          hint={`Now ${series.next_number} (next: ${series.preview}). It can be raised, never lowered.`}
          error={errors.next_number}
        />
        <Hint className="md:col-span-2">A change applies to numbers issued after it; numbers already issued stay as they are.</Hint>
      </form>
    </SidePanel>
  )
}
