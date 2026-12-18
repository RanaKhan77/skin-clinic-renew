import { useState } from 'react'
import type { Options } from './receptionApi'

// The visit choice of Reception: doctor, department and visit type, and the request body made
// from it.

export type VisitChoice = { doctorId: string; departmentId: string; typeId: string }

/** The visit type the server defaults to (the locked "consultation" value), chosen for the user. */
function defaultType(options: Options): string {
  const found = options.appointment_types.find((t) => t.system_code === 'consultation')
  return found ? String(found.id) : ''
}

export const emptyChoice = (options: Options): VisitChoice => ({ doctorId: '', departmentId: '', typeId: defaultType(options) })

/** The request body of a visit: what was chosen, nothing else. */
export function visitBody(choice: VisitChoice) {
  return {
    ...(choice.doctorId ? { doctor_id: Number(choice.doctorId) } : {}),
    ...(choice.departmentId ? { department_id: Number(choice.departmentId) } : {}),
    ...(choice.typeId ? { appointment_type_id: Number(choice.typeId) } : {}),
  }
}

/** Where the server's field names for the visit land: ``visit.doctor_id`` and ``doctor_id`` alike. */
export const visitFieldOf = (field: string | null): keyof VisitErrors | null => {
  const name = (field ?? '').replace(/^visit\./, '')
  return name === 'doctor_id' || name === 'department_id' || name === 'appointment_type_id' ? name : null
}
export type VisitErrors = { doctor_id?: string; department_id?: string; appointment_type_id?: string }

export function useVisitChoice(options: Options) {
  const [choice, setChoice] = useState<VisitChoice>(() => emptyChoice(options))
  const chooseDoctor = (doctorId: string) => {
    const doctor = options.doctors.find((d) => String(d.id) === doctorId)
    setChoice((c) => ({ ...c, doctorId, departmentId: doctor?.department_id ? String(doctor.department_id) : c.departmentId }))
  }
  return {
    choice,
    chooseDoctor,
    chooseDepartment: (departmentId: string) => setChoice((c) => ({ ...c, departmentId })),
    chooseType: (typeId: string) => setChoice((c) => ({ ...c, typeId })),
    reset: () => setChoice(emptyChoice(options)),
  }
}
