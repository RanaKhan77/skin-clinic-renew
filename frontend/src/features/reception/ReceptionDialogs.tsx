import { Dialog } from '../../components/ui/Dialog'
import { CloseDuplicateDialog, ReopenDialog } from './CloseDuplicateDialog'
import { EditPatientDialog } from './EditPatientDialog'
import { NewVisitDialog } from './NewVisitDialog'
import { OpSlipDialog } from './OpSlip'
import { PatientSummary } from './PatientSummary'
import type { PatientRef, Slip } from './receptionApi'

/** The dialog open on a Reception screen, if any. Both screens share the same set. */
export type DialogState =
  | { kind: 'details' | 'visit' | 'edit' | 'close' | 'reopen'; patient: PatientRef }
  | { kind: 'slip'; slip: Slip }
  | null

export function ReceptionDialogs({
  state,
  setState,
  onDone,
}: {
  state: DialogState
  setState: (state: DialogState) => void
  /** A change was saved: the screen shows this text. */
  onDone: (text: string) => void
}) {
  if (!state) return null
  const close = () => setState(null)
  const done = (text: string) => {
    setState(null)
    onDone(text)
  }
  switch (state.kind) {
    case 'details':
      return (
        <Dialog title={`Details · ${state.patient.full_name}`} wide onClose={close}>
          <PatientSummary patientId={state.patient.id} onOpen={setState} />
        </Dialog>
      )
    case 'visit':
      return <NewVisitDialog patient={state.patient} onClose={close} onOpened={(slip) => setState({ kind: 'slip', slip })} />
    case 'edit':
      return <EditPatientDialog patient={state.patient} onClose={close} onDone={done} />
    case 'close':
      return <CloseDuplicateDialog patient={state.patient} onClose={close} onDone={done} />
    case 'reopen':
      return <ReopenDialog patient={state.patient} onClose={close} onDone={done} />
    case 'slip':
      return <OpSlipDialog slip={state.slip} onClose={close} />
  }
}
