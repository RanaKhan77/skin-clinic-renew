import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardHead } from '../../components/ui/Card'
import { Hint, Note } from '../../components/ui/Misc'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { DuplicateList } from './DuplicateList'
import { useRequestId } from './idempotency'
import { PatientFields } from './PatientFields'
import { EMPTY_PATIENT, patientFieldOf, toBody, type PatientErrors, type PatientField, type PatientValues } from './patientValues'
import { ChargesPreview, VisitFields } from './VisitFields'
import { useVisitChoice, visitBody, visitFieldOf, type VisitErrors } from './visitChoice'
import {
  duplicatesOf, keys, useDebounced, useReceptionOptions,
  type DuplicateRow, type Options, type PatientRef, type Slip,
} from './receptionApi'

// The New patient form of Reception › Register (prototype "New patient"; PRD #44 req. 2 to 5, 7):
// the patient's details, the possible duplicates before saving, and the visit that opens in the
// same step (doctor, department, visit type, the charges due). "Save and open visit" registers the
// patient and opens the visit; the OP slip follows.

export function NewPatientCard({
  onRegistered,
  onDetails,
  onVisit,
}: {
  onRegistered: (slip: Slip) => void
  onDetails: (patient: PatientRef) => void
  onVisit: (patient: PatientRef) => void
}) {
  const options = useReceptionOptions()
  return (
    <Card aria-labelledby="new-patient-title">
      <CardHead id="new-patient-title" title="New patient" actions={<Hint>Patient number is given on save</Hint>} />
      {options.isPending ? (
        <LoadingState label="Loading the form…" />
      ) : options.isError ? (
        <ErrorState message={options.error.message} onRetry={() => void options.refetch()} />
      ) : (
        <NewPatientForm options={options.data} onRegistered={onRegistered} onDetails={onDetails} onVisit={onVisit} />
      )}
    </Card>
  )
}

function NewPatientForm({
  options, onRegistered, onDetails, onVisit,
}: {
  options: Options
  onRegistered: (slip: Slip) => void
  onDetails: (patient: PatientRef) => void
  onVisit: (patient: PatientRef) => void
}) {
  const { branch } = useAuth()
  const queryClient = useQueryClient()
  const request = useRequestId()
  const [values, setValues] = useState<PatientValues>(EMPTY_PATIENT)
  const visit = useVisitChoice(options)
  const [errors, setErrors] = useState<PatientErrors>({})
  const [visitErrors, setVisitErrors] = useState<VisitErrors>({})
  const [error, setError] = useState<string | null>(null)
  const [refused, setRefused] = useState<DuplicateRow[] | null>(null)

  // The live check while typing: the same server rule as the save (one authority).
  const probe = useDebounced({
    mobile: values.mobile.trim(),
    full_name: values.full_name.trim(),
    age: values.age.trim(),
    date_of_birth: values.date_of_birth.trim(),
  })
  const age = Number(probe.age)
  const born = probe.date_of_birth ? { date_of_birth: probe.date_of_birth } : probe.age && Number.isInteger(age) ? { age } : null
  const probeBody = {
    ...(probe.mobile ? { mobile: probe.mobile } : {}),
    ...(probe.full_name && born ? { full_name: probe.full_name, ...born } : {}),
  }
  const live = useQuery({
    queryKey: keys.duplicates(branch?.id, probeBody),
    queryFn: () => api<{ items: DuplicateRow[] }>('/patients/duplicates', { json: probeBody }),
    enabled: Object.keys(probeBody).length > 0,
    staleTime: 0,
  })

  const register = useMutation({
    mutationFn: (confirmNew: boolean) => {
      const body = { ...toBody(values), visit: visitBody(visit.choice), ...(confirmNew ? { confirm_new: true } : {}) }
      return api<{ slip: Slip }>('/patients', { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: async (out) => {
      request.forget()
      setValues(EMPTY_PATIENT)
      visit.reset()
      setRefused(null)
      onRegistered(out.slip)
      await queryClient.invalidateQueries({ queryKey: keys.all })
    },
    onError: (err) => {
      const found = duplicatesOf(err)
      if (found) return setRefused(found)
      if (!(err instanceof ApiError)) return setError(String(err))
      const field = patientFieldOf(err.field)
      const visitField = visitFieldOf(err.field)
      if (field) setErrors({ [field]: err.message })
      else if (visitField) setVisitErrors({ [visitField]: err.message })
      else setError(err.message)
    },
  })

  const submit = (confirmNew: boolean) => {
    setErrors({})
    setVisitErrors({})
    setError(null)
    if (!confirmNew) setRefused(null)
    register.mutate(confirmNew)
  }
  const change = (field: PatientField, value: string) => {
    setValues((v) => ({ ...v, [field]: value }))
    setErrors((e) => ({ ...e, [field]: undefined }))
    setRefused(null)
  }
  const listed = refused ?? (Object.keys(probeBody).length > 0 ? (live.data?.items ?? []) : [])

  return (
    <CardBody>
      <form
        aria-label="New patient"
        noValidate
        autoComplete="off"
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault()
          submit(false)
        }}
      >
        {error ? <Note tone="error">{error}</Note> : null}
        <PatientFields
          values={values}
          errors={errors}
          options={options}
          onChange={change}
          mobileNote={
            listed.length > 0 ? (
              <DuplicateList items={listed} onDetails={onDetails} onVisit={onVisit}>
                {refused ? (
                  <Button size="sm" busy={register.isPending} onClick={() => submit(true)}>
                    Different person: save as new
                  </Button>
                ) : null}
              </DuplicateList>
            ) : undefined
          }
        />
        <h3>Visit</h3>
        <VisitFields
          options={options}
          choice={visit.choice}
          errors={visitErrors}
          onDoctor={(v) => {
            setVisitErrors((e) => ({ ...e, doctor_id: undefined }))
            visit.chooseDoctor(v)
          }}
          onDepartment={visit.chooseDepartment}
          onType={visit.chooseType}
        />
        <ChargesPreview doctorId={visit.choice.doctorId} patientId={null} />
        <div className="flex justify-end">
          <Button type="submit" variant="primary" busy={register.isPending}>
            Save and open visit
          </Button>
        </div>
      </form>
    </CardBody>
  )
}
