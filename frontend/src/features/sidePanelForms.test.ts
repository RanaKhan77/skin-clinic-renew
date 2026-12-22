/// <reference types="node" />
import { readFileSync } from 'node:fs'

import { describe, expect, it } from 'vitest'

// Every add and edit form opens in the side panel (#108 AC3); confirmations and short reasons stay centred windows.
const IN_PANEL = [
  'admin/BranchForm.tsx',
  'admin/DepartmentList.tsx',
  'admin/UserForm.tsx',
  'appointments/AppointmentDialog.tsx',
  'appointments/BookingDialog.tsx',
  'appointments/ScheduleDialogs.tsx',
  'billing/DayClosePage.tsx',
  'billing/PaymentsPage.tsx',
  'checklists/ChecklistsPage.tsx',
  'followups/AddFollowUpDialog.tsx',
  'followups/LogCallPanel.tsx',
  'journeys/JourneyFormDialog.tsx',
  'journeys/RecordSessionDialog.tsx',
  'masters/DoctorForm.tsx',
  'masters/MasterForm.tsx',
  'masters/TreatmentForm.tsx',
  'pharmacy/AdjustDialog.tsx',
  'pharmacy/PaymentDialogs.tsx',
  'pharmacy/ReturnDialog.tsx',
  'reception/EditPatientDialog.tsx',
  'reception/NewVisitDialog.tsx',
  'settings/NumberSeriesTable.tsx',
]
const CENTRED = [
  'admin/UsersPage.tsx',
  'appointments/MissedTab.tsx',
  'billing/parts.tsx',
  'consultations/ReopenDialog.tsx',
  'followups/FollowUpDialogs.tsx',
  'journeys/ActionDialog.tsx',
  'migration/MasterReviewPage.tsx',
  'pharmacy/CancelInvoiceDialog.tsx',
  'reception/CloseDuplicateDialog.tsx',
]

describe('forms and windows', () => {
  it.each(IN_PANEL)('%s opens its form in the side panel', (file) => {
    expect(readFileSync(`src/features/${file}`, 'utf8')).toContain('<SidePanel')
  })
  it.each(CENTRED)('%s keeps its confirmation or reason in a centred window', (file) => {
    const source = readFileSync(`src/features/${file}`, 'utf8')
    expect(source).toMatch(/<(Dialog|ReasonDialog)\b/)
    expect(source).not.toContain('<SidePanel')
  })

  it.each(IN_PANEL)('%s has no footer button that closes the panel without the discard question', (file) => {
    const source = readFileSync(`src/features/${file}`, 'utf8')
    const footers = source.match(/<Button onClick=\{onClose\}>[^<]*<\/Button>/g) ?? []
    // Only the notices that are not panels (Clash window, Cancel payment) may keep a plain button.
    const allowed = file === 'appointments/ScheduleDialogs.tsx' ? 1 : file === 'pharmacy/PaymentDialogs.tsx' ? 1 : 0
    expect(footers.length).toBe(allowed)
  })

  it('the Departments panel saves inline, so it never claims unsaved changes', () => {
    expect(readFileSync('src/features/admin/DepartmentList.tsx', 'utf8')).toContain('dirty={false}')
  })

  it('the doctor panel is full width and moves its saved mark with the doctor version', () => {
    const source = readFileSync('src/features/masters/DoctorForm.tsx', 'utf8')
    expect(source).toMatch(/<SidePanel\s+full\b/)
    expect(source).toContain('savedMark={mark}')
  })
})
