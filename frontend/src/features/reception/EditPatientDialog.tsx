import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Hint, Note } from '../../components/ui/Misc'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { api, ApiError } from '../../lib/api'
import { DuplicateList } from './DuplicateList'
import { PatientFields } from './PatientFields'
import { changes, patientFieldOf, valuesOf, type PatientErrors, type PatientField, type PatientValues } from './patientValues'
import { duplicatesOf, keys, useReceptionOptions, usePatientDetails, type DuplicateRow, type Options, type PatientDetails, type PatientRef } from './receptionApi'

// Edit patient details (prototype action editPatient; PRD #44 req. 6, AC-REG-04). Only the changed
// fields are sent, with the version of the copy that was loaded: an outdated copy is refused by the
// server and the user loads the latest details. Every change is kept in Admin › Activity history.

export function EditPatientDialog({ patient, onClose, onDone }: { patient: PatientRef; onClose: () => void; onDone: (text: string) => void }) {
  const options = useReceptionOptions()
  const details = usePatientDetails(patient.id)
  const title = `Edit details · ${patient.patient_number}`
  if (options.isError || details.isError) {
    const failed = options.isError ? options.error : details.error!
    return (
      <SidePanel title={title} wide onClose={onClose}>
        <ErrorState message={failed.message} onRetry={() => void (options.isError ? options.refetch() : details.refetch())} />
      </SidePanel>
    )
  }
  if (options.isPending || details.isPending)
    return (
      <SidePanel title={title} wide onClose={onClose}>
        <LoadingState label="Loading the details…" />
      </SidePanel>
    )
  return (
    <EditForm
      title={title}
      patient={details.data}
      options={options.data}
      onClose={onClose}
      onDone={onDone}
      onReload={async () => {
        await details.refetch()
      }}
    />
  )
}

function EditForm({
  title, patient, options, onClose, onDone, onReload,
}: {
  title: string
  patient: PatientDetails
  options: Options
  onClose: () => void
  onDone: (text: string) => void
  onReload: () => Promise<void>
}) {
  const queryClient = useQueryClient()
  const before = valuesOf(patient)
  const [values, setValues] = useState<PatientValues>(before)
  const [errors, setErrors] = useState<PatientErrors>({})
  const [error, setError] = useState<string | null>(null)
  const [stale, setStale] = useState(false)
  const [duplicates, setDuplicates] = useState<DuplicateRow[] | null>(null)
  const [reloading, setReloading] = useState(false)
  // The latest details arrived (after "Load the latest details"): the form shows them.
  const [shown, setShown] = useState(patient)
  if (shown !== patient) {
    setShown(patient)
    setValues(valuesOf(patient))
    setErrors({})
    setError(null)
    setStale(false)
    setDuplicates(null)
  }

  const save = useMutation({
    mutationFn: ({ patch, confirm }: { patch: Record<string, unknown>; confirm: boolean }) =>
      api<PatientDetails>(`/patients/${patient.id}`, {
        method: 'PATCH',
        json: { ...patch, version: patient.version, ...(confirm ? { confirm_new: true } : {}) },
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.all })
      onDone(`Details of ${patient.patient_number} saved. The change is kept in the activity history.`)
    },
    onError: (err) => {
      const found = duplicatesOf(err)
      if (found) return setDuplicates(found)
      if (!(err instanceof ApiError)) return setError(String(err))
      const field = patientFieldOf(err.field)
      if (err.code === 'stale_record') setStale(true)
      if (field) setErrors({ [field]: err.message })
      else setError(err.message)
    },
  })

  const submit = (confirm: boolean) => {
    setError(null)
    setErrors({})
    setStale(false)
    const patch = changes(before, values)
    if (Object.keys(patch).length === 0) {
      setError('Nothing changed.')
      return
    }
    if (!confirm) setDuplicates(null)
    save.mutate({ patch, confirm })
  }

  const change = (field: PatientField, value: string) => {
    setValues((v) => ({ ...v, [field]: value }))
    setErrors((e) => ({ ...e, [field]: undefined }))
    setDuplicates(null)
  }

  return (
    <SidePanel
      title={title}
      wide
      onClose={onClose}
      footer={
        <>
          <PanelCancel>Cancel</PanelCancel>
          <Button variant="primary" busy={save.isPending} onClick={() => submit(false)}>
            Save changes
          </Button>
        </>
      }
    >
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault()
          submit(false)
        }}
      >
        {error ? <Note tone={error === 'Nothing changed.' ? 'info' : 'error'}>{error}</Note> : null}
        {stale ? (
          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              busy={reloading}
              onClick={async () => {
                setReloading(true)
                try {
                  await onReload()
                } finally {
                  setReloading(false)
                }
              }}
            >
              Load the latest details
            </Button>
            <Hint>Your changes in this form are replaced by what is saved now.</Hint>
          </div>
        ) : null}
        {duplicates ? (
          <DuplicateList items={duplicates}>
            <Button size="sm" onClick={() => submit(true)}>
              Different person: save anyway
            </Button>
          </DuplicateList>
        ) : null}
        <PatientFields values={values} errors={errors} options={options} onChange={change} />
        <Hint>Every change is kept in the activity history, with the old and the new value.</Hint>
      </form>
    </SidePanel>
  )
}
