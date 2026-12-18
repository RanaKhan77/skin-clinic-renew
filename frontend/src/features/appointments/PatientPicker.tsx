import { useState, type ReactNode } from 'react'
import { Button } from '../../components/ui/Button'
import { Hint, Note } from '../../components/ui/Misc'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { DuplicateList } from '../reception/DuplicateList'
import { PatientFields } from '../reception/PatientFields'
import type { PatientErrors, PatientField, PatientValues } from '../reception/patientValues'
import { refOf, useDebounced, usePatientSearch, useReceptionOptions, type DuplicateRow, type PatientRef } from '../reception/receptionApi'

// The patient of a booking (PRD #55 req. 17): an existing patient found with F-06's search, or a
// new patient with F-06's own fields. The server applies F-06's required fields and its duplicate
// check; the list of possible duplicates comes back from there.

export type PatientMode = 'existing' | 'new'

/** Finds an existing patient by name, mobile or patient number; the chosen one is shown with Change. */
export function ExistingPatient({
  chosen,
  error,
  onChoose,
}: {
  chosen: PatientRef | null
  error?: string
  onChoose: (patient: PatientRef | null) => void
}) {
  const [text, setText] = useState('')
  const q = useDebounced(text.trim())
  const search = usePatientSearch(q, 'all', 1, q.length >= 2)
  if (chosen)
    return (
      <Note tone="ok">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span>
            <b>{chosen.full_name}</b> · {chosen.patient_number}
            {chosen.mobile ? ` · ${chosen.mobile}` : ''}
          </span>
          <Button size="sm" onClick={() => onChoose(null)}>
            Change patient
          </Button>
        </div>
      </Note>
    )
  return (
    <div className="flex flex-col gap-2">
      <TextField
        label="Find a patient"
        type="search"
        autoComplete="off"
        hint="Name, mobile or patient number"
        error={error}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      {q.length < 2 ? null : search.isPending ? (
        <LoadingState label="Searching…" />
      ) : search.isError ? (
        <ErrorState message={search.error.message} onRetry={() => void search.refetch()} />
      ) : search.data.items.length === 0 ? (
        <Hint>No patient matches. Use New patient to register one.</Hint>
      ) : (
        <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
          {search.data.items.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center justify-between gap-2">
              <span>
                {p.full_name} · {p.patient_number}
                {p.mobile ? ` · ${p.mobile}` : ''}
              </span>
              <Button size="sm" aria-label={`Choose ${p.full_name}`} onClick={() => onChoose(refOf(p))}>
                Choose
              </Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/** F-06's patient fields for a new patient, with the duplicate list a refused save returned. */
export function NewPatient({
  values,
  errors,
  duplicates,
  confirm,
  onChange,
}: {
  values: PatientValues
  errors: PatientErrors
  duplicates: DuplicateRow[] | null
  /** The "Different person: save as new" button, shown with the list. */
  confirm: ReactNode
  onChange: (field: PatientField, value: string) => void
}) {
  const options = useReceptionOptions()
  if (options.isPending) return <LoadingState label="Loading the form…" />
  if (options.isError) return <ErrorState message={options.error.message} onRetry={() => void options.refetch()} />
  return (
    <PatientFields
      values={values}
      errors={errors}
      options={options.data}
      onChange={onChange}
      mobileNote={duplicates && duplicates.length > 0 ? <DuplicateList items={duplicates}>{confirm}</DuplicateList> : undefined}
    />
  )
}
