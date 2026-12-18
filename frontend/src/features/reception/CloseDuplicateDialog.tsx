import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Dialog } from '../../components/ui/Dialog'
import { Hint, Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { keys, useDebounced, usePatientDetails, usePatientSearch, type PatientDetails, type PatientRef, type PatientRow } from './receptionApi'

// Close a duplicate record into the patient it duplicates (prototype action markDup; REQ-REG-009)
// and reopen it again. Nothing is deleted: the closed record stays readable and keeps its visits.

const label = (p: PatientRow) => [p.full_name, p.patient_number, p.mobile].filter(Boolean).join(' · ')

export function CloseDuplicateDialog({ patient, onClose, onDone }: { patient: PatientRef; onClose: () => void; onDone: (text: string) => void }) {
  const details = usePatientDetails(patient.id)
  const title = `Close duplicate · ${patient.full_name}`
  if (details.isPending)
    return (
      <Dialog title={title} onClose={onClose}>
        <LoadingState label="Loading the record…" />
      </Dialog>
    )
  if (details.isError)
    return (
      <Dialog title={title} onClose={onClose}>
        <ErrorState message={details.error.message} onRetry={() => void details.refetch()} />
      </Dialog>
    )
  return <CloseForm title={title} patient={patient} version={details.data.version} onClose={onClose} onDone={onDone} onStale={() => void details.refetch()} />
}

function CloseForm({
  title, patient, version, onClose, onDone, onStale,
}: {
  title: string
  patient: PatientRef
  version: number
  onClose: () => void
  onDone: (text: string) => void
  onStale: () => void
}) {
  const queryClient = useQueryClient()
  const [find, setFind] = useState(patient.mobile ?? patient.full_name)
  const [keptId, setKeptId] = useState('')
  const [reason, setReason] = useState('')
  const [errors, setErrors] = useState<{ kept?: string; reason?: string }>({})
  const [error, setError] = useState<string | null>(null)
  const [hasDuplicates, setHasDuplicates] = useState(false)
  const found = usePatientSearch(useDebounced(find.trim()), 'all', 1)
  const candidates = (found.data?.items ?? []).filter((p) => p.id !== patient.id)

  const close = useMutation({
    mutationFn: () =>
      api<PatientDetails>(`/patients/${patient.id}/close`, {
        json: { ...(keptId ? { kept_patient_id: Number(keptId) } : {}), reason, version },
      }),
    onSuccess: async () => {
      const kept = candidates.find((p) => String(p.id) === keptId)
      await queryClient.invalidateQueries({ queryKey: keys.all })
      onDone(`${patient.patient_number} closed; ${kept?.patient_number ?? 'the kept patient'} is the record to use.`)
    },
    onError: (err) => {
      if (!(err instanceof ApiError)) return setError(String(err))
      if (err.field === 'kept_patient_id') setErrors({ kept: err.message })
      else if (err.field === 'reason') setErrors({ reason: err.message })
      else setError(err.message)
      if (err.code === 'stale_record') onStale()
      setHasDuplicates(err.code === 'patient_has_duplicates')
    },
  })
  const submit = () => {
    setErrors({})
    setError(null)
    setHasDuplicates(false)
    close.mutate()
  }
  return (
    <Dialog
      title={title}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="danger" busy={close.isPending} onClick={submit}>
            Close this record
          </Button>
        </>
      }
    >
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        <Hint>
          Use this when the same person was registered twice. This record ({patient.patient_number}) is closed for new visits and
          hidden from search. Its visits and documents stay on it, and it links to the record you keep. An administrator can reopen it.
        </Hint>
        {error ? (
          <Note tone="error">
            {error}
            {hasDuplicates ? ' Some of those records may be at a branch you cannot see; ask an administrator who can see every branch.' : ''}
          </Note>
        ) : null}
        <TextField label="Find the record to keep" type="search" autoComplete="off" hint="Name, mobile or patient number." value={find} onChange={(e) => setFind(e.target.value)} />
        {found.isError ? <Note tone="error">{found.error.message}</Note> : null}
        <Select
          label="Record to keep"
          required
          value={keptId}
          error={errors.kept}
          onChange={(e) => {
            setKeptId(e.target.value)
            setErrors((x) => ({ ...x, kept: undefined }))
          }}
          options={[
            { value: '', label: found.isPending ? 'Searching…' : candidates.length ? 'Choose…' : 'No other patient found' },
            ...candidates.map((p) => ({ value: p.id, label: label(p) })),
          ]}
        />
        <TextField
          label="Reason"
          required
          placeholder="Registered twice"
          value={reason}
          error={errors.reason}
          onChange={(e) => {
            setReason(e.target.value)
            setErrors((x) => ({ ...x, reason: undefined }))
          }}
        />
      </form>
    </Dialog>
  )
}

export function ReopenDialog({ patient, onClose, onDone }: { patient: PatientRef; onClose: () => void; onDone: (text: string) => void }) {
  const queryClient = useQueryClient()
  const details = usePatientDetails(patient.id)
  const [error, setError] = useState<string | null>(null)
  const reopen = useMutation({
    mutationFn: (version: number) => api<PatientDetails>(`/patients/${patient.id}/reopen`, { json: { version } }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.all })
      onDone(`${patient.patient_number} reopened. It appears in search and takes visits again.`)
    },
    onError: (err) => {
      setError(err instanceof ApiError ? err.message : String(err))
      if (err instanceof ApiError && err.code === 'stale_record') void details.refetch()
    },
  })
  return (
    <Dialog
      title={`Reopen · ${patient.full_name}`}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button
            variant="primary"
            busy={reopen.isPending}
            disabled={!details.data}
            onClick={() => {
              setError(null)
              reopen.mutate(details.data!.version)
            }}
          >
            Reopen this record
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        {error ? <Note tone="error">{error}</Note> : null}
        {details.isError ? <ErrorState message={details.error.message} onRetry={() => void details.refetch()} /> : null}
        <Hint>
          Reopen {patient.patient_number} if it was closed as a duplicate by mistake. It appears in search again and takes new visits
          and edits. The reopening is kept in the activity history.
        </Hint>
      </div>
    </Dialog>
  )
}
