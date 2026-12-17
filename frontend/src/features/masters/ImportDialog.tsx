import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { DataTable } from '../../components/ui/DataTable'
import { Dialog } from '../../components/ui/Dialog'
import { Hint, Note } from '../../components/ui/Misc'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError, downloadFile, newRequestId } from '../../lib/api'
import type { ImportReport, ImportRow, MasterMeta } from './mastersApi'

// Excel import of one master (F-04-T4/T5; PRD #25 req. 9; REQ-MST-007, D-26): download the
// template, choose the filled file, see every row's errors before anything is saved, then save the
// valid rows together. The file is sent again on save (the server keeps nothing between the two).
// Shown only while the setting masters.excel_import is on and the user may change the master.

const XLSX = '.xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'

export function ImportDialog({ meta, onClose }: { meta: MasterMeta; onClose: () => void }) {
  const client = useQueryClient()
  const [file, setFile] = useState<File | null>(null)
  const [requestId, setRequestId] = useState(newRequestId)
  const [report, setReport] = useState<ImportReport | null>(null)
  const [result, setResult] = useState<ImportReport | null>(null)
  const [error, setError] = useState<string | null>(null)
  const message = (err: unknown) => setError(err instanceof ApiError ? err.message : String(err))

  const send = (path: 'preview' | 'save') => {
    const form = new FormData()
    form.append('file', file!)
    return api<ImportReport>(`/admin/masters/${meta.key}/import/${path}`, { form, idempotencyKey: path === 'save' ? requestId : undefined })
  }
  const template = useMutation({ mutationFn: () => downloadFile(`/admin/masters/${meta.key}/import/template`, `${meta.key}-import-template.xlsx`), onError: message })
  const preview = useMutation({ mutationFn: () => send('preview'), onSuccess: setReport, onError: message })
  const save = useMutation({
    mutationFn: () => send('save'),
    onSuccess: async (saved) => {
      setResult(saved)
      await client.invalidateQueries({ queryKey: ['masters'] })
    },
    onError: message,
  })

  const counts = report?.counts
  const toSave = counts ? counts.add + counts.update : 0
  const withErrors = (report?.rows ?? []).filter((r) => r.errors.length > 0)

  return (
    <Dialog
      wide
      title={`Import · ${meta.title}`}
      onClose={onClose}
      footer={
        result ? (
          <Button variant="primary" onClick={onClose}>
            Done
          </Button>
        ) : (
          <>
            <Button onClick={onClose}>Cancel</Button>
            {report ? (
              <Button variant="primary" disabled={toSave === 0} busy={save.isPending} onClick={() => save.mutate()}>
                {withErrors.length > 0 ? `Save ${toSave} rows, skip ${withErrors.length} with errors` : `Save ${toSave} rows`}
              </Button>
            ) : (
              <Button variant="primary" disabled={!file} busy={preview.isPending} onClick={() => { setError(null); preview.mutate() }}>
                Check the file
              </Button>
            )}
          </>
        )
      }
    >
      <div className="flex flex-col gap-4">
        {error ? <Note tone="error">{error}</Note> : null}
        <div className="flex flex-wrap items-center gap-3">
          <Button size="sm" icon="file" busy={template.isPending} onClick={() => template.mutate()}>
            Download the template
          </Button>
          <Hint>One row per value, with the columns of the template. Rows with a known code or name update it.</Hint>
        </div>
        <TextField
          label="Excel file (.xlsx)"
          type="file"
          accept={XLSX}
          disabled={save.isPending || !!result}
          onChange={(e) => {
            setFile(e.target.files?.[0] ?? null)
            setReport(null)
            setResult(null)
            setError(null)
            setRequestId(newRequestId())
          }}
        />
        {result ? (
          <Note tone="ok">
            Saved {result.saved ?? 0} rows; skipped {result.skipped ?? 0}.
          </Note>
        ) : null}
        {report && counts ? (
          <>
            <Note tone={withErrors.length > 0 ? 'warn' : 'info'}>
              {counts.rows} rows: {counts.add} to add, {counts.update} to update, {counts.unchanged} unchanged, {counts.errors} with errors.
              {result ? null : ' Nothing is saved until you save.'}
            </Note>
            {withErrors.length > 0 ? (
              <DataTable<ImportRow>
                label="Rows with errors"
                rows={withErrors}
                rowKey={(r) => r.row}
                columns={[
                  { key: 'row', header: 'Row', cell: (r) => String(r.row) },
                  { key: 'key', header: 'Value', cell: (r) => r.key ?? '—' },
                  {
                    key: 'errors',
                    header: 'Errors',
                    cell: (r) => (
                      <div className="flex flex-col gap-0.5">
                        {r.errors.map((e, i) => (
                          <span key={i}>{e.message}</span>
                        ))}
                      </div>
                    ),
                  },
                ]}
              />
            ) : null}
          </>
        ) : null}
      </div>
    </Dialog>
  )
}
