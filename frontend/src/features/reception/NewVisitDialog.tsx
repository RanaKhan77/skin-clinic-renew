import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Note } from '../../components/ui/Misc'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { api, ApiError } from '../../lib/api'
import { keys as assessmentKeys } from '../assessments/assessmentsApi'
import { useRequestId } from './idempotency'
import { ChargesPreview, VisitFields } from './VisitFields'
import { useVisitChoice, visitBody, visitFieldOf, type VisitErrors } from './visitChoice'
import { keys, useReceptionOptions, type Options, type PatientRef, type Slip } from './receptionApi'

// New visit for an existing patient (prototype action newVisit; PRD #44 req. 7): doctor, department
// and visit type, the charges due from the server, and the visit opens with one request id.

export function NewVisitDialog({ patient, onClose, onOpened }: { patient: PatientRef; onClose: () => void; onOpened: (slip: Slip) => void }) {
  const options = useReceptionOptions()
  const title = `New visit · ${patient.full_name}`
  if (options.isPending)
    return (
      <SidePanel title={title} onClose={onClose}>
        <LoadingState label="Loading the choices…" />
      </SidePanel>
    )
  if (options.isError)
    return (
      <SidePanel title={title} onClose={onClose}>
        <ErrorState message={options.error.message} onRetry={() => void options.refetch()} />
      </SidePanel>
    )
  return <VisitForm title={title} patient={patient} options={options.data} onClose={onClose} onOpened={onOpened} />
}

function VisitForm({
  title, patient, options, onClose, onOpened,
}: {
  title: string
  patient: PatientRef
  options: Options
  onClose: () => void
  onOpened: (slip: Slip) => void
}) {
  const queryClient = useQueryClient()
  const visit = useVisitChoice(options)
  const request = useRequestId()
  const [errors, setErrors] = useState<VisitErrors>({})
  const [error, setError] = useState<string | null>(null)
  const open = useMutation({
    mutationFn: () => {
      const body = visitBody(visit.choice)
      return api<{ slip: Slip }>(`/patients/${patient.id}/visits`, { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: (out) => {
      request.forget()
      // The visits panel and the Last visit column show the new visit.
      void queryClient.invalidateQueries({ queryKey: keys.all })
      // The Assessment section of the panel offers the new visit's assessment (F-07).
      void queryClient.invalidateQueries({ queryKey: assessmentKeys.all })
      onOpened(out.slip)
    },
    onError: (err) => {
      const field = err instanceof ApiError ? visitFieldOf(err.field) : null
      if (field && err instanceof ApiError) setErrors({ [field]: err.message })
      else setError(err instanceof ApiError ? err.message : String(err))
    },
  })
  const submit = () => {
    setErrors({})
    setError(null)
    open.mutate()
  }
  return (
    <SidePanel
      title={title}
      onClose={onClose}
      footer={
        <>
          <PanelCancel>Cancel</PanelCancel>
          <Button variant="primary" busy={open.isPending} onClick={submit}>
            Open visit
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
        {error ? <Note tone="error">{error}</Note> : null}
        <VisitFields
          options={options}
          choice={visit.choice}
          errors={errors}
          onDoctor={(v) => {
            setErrors((e) => ({ ...e, doctor_id: undefined }))
            visit.chooseDoctor(v)
          }}
          onDepartment={visit.chooseDepartment}
          onType={visit.chooseType}
        />
        <ChargesPreview doctorId={visit.choice.doctorId} patientId={patient.id} />
      </form>
    </SidePanel>
  )
}
