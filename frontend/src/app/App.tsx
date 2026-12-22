import { QueryClientProvider } from '@tanstack/react-query'
import { lazy, Suspense, type ReactNode } from 'react'
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router'
import { AppShell } from '../components/layout/AppShell'
import { allowed } from '../components/layout/menu'
import { LoadingState } from '../components/ui/States'
import { ChangePasswordPage } from '../features/account/ChangePasswordPage'
import { ActivityPage } from '../features/admin/ActivityPage'
import { BranchesPage } from '../features/admin/BranchesPage'
import { UsersPage } from '../features/admin/UsersPage'
import { LockScreen } from '../features/auth/LockScreen'
import { SignInPage } from '../features/auth/SignInPage'
import { HomePage } from '../features/home/HomePage'
import { NotFoundPage } from '../features/home/NotFoundPage'
import { AppointmentsPage } from '../features/appointments/AppointmentsPage'
import { AssessmentFormPage } from '../features/assessments/AssessmentFormPage'
import { AssessmentViewPage } from '../features/assessments/AssessmentViewPage'
import { ChecklistPage } from '../features/checklists/ChecklistPage'
import { BillingPage } from '../features/billing/BillingPage'
import { BillPage } from '../features/billing/BillPage'
import { DayClosePage } from '../features/billing/DayClosePage'
import { NewProcedureBillPage } from '../features/billing/NewProcedureBillPage'
import { PatientBillsPage } from '../features/billing/PatientBillsPage'
import { PaymentsPage } from '../features/billing/PaymentsPage'
import { PrintPage } from '../features/billing/prints/PrintPage'
import { CaseSheetPage } from '../features/consultations/CaseSheetPage'
import { ConsultationPage } from '../features/consultations/ConsultationPage'
import { QueuePage } from '../features/consultations/QueuePage'
import { ChecklistsPage } from '../features/checklists/ChecklistsPage'
import { FollowUpsPage } from '../features/followups/FollowUpsPage'
import { JourneyPage } from '../features/journeys/JourneyPage'
import { TreatmentsPage } from '../features/journeys/TreatmentsPage'
import { MasterReviewPage } from '../features/migration/MasterReviewPage'
import { PurchaseDetailPage } from '../features/pharmacy/PurchaseDetailPage'
import { PurchasesPage } from '../features/pharmacy/PurchasesPage'
import { StockPage } from '../features/pharmacy/StockPage'
import { SupplierPage } from '../features/pharmacy/SupplierPage'
import { SuppliersPage } from '../features/pharmacy/SuppliersPage'
import { PatientsPage } from '../features/reception/PatientsPage'
import { RegisterPage } from '../features/reception/RegisterPage'
import { SettingsPage } from '../features/settings/SettingsPage'
import { AuthProvider } from '../lib/auth'
import { useAuth } from '../lib/authContext'
import { makeQueryClient } from '../lib/queryClient'
import { useIdle } from '../lib/useIdle'

// Development only: left out of the production build.
const GalleryPage = import.meta.env.DEV
  ? lazy(() => import('../features/dev/GalleryPage').then((m) => ({ default: m.GalleryPage })))
  : () => null

// Admin › Masters is a large screen used by few people: loaded when first opened.
const MastersPage = lazy(() => import('../features/masters/MastersPage').then((m) => ({ default: m.MastersPage })))

const PASSWORD_PATH = '/account/password'

/** A screen only for users with its permission (or any of a list); others see "not found" (the
 *  server checks too). */
function RequirePermission({ permission, children }: { permission: string | string[]; children: ReactNode }) {
  const { can } = useAuth()
  return allowed(can, permission) ? children : <NotFoundPage />
}

function RequireSignIn({ children }: { children: ReactNode }) {
  const { status, user } = useAuth()
  const location = useLocation()
  const [locked, unlock] = useIdle(user?.idle_lock_minutes ?? 0, status === 'signedIn')
  if (status === 'loading') return <LoadingState label="Opening…" />
  if (status === 'signedOut') return <Navigate to="/sign-in" replace state={{ from: location.pathname }} />
  // A temporary password set by an administrator: nothing else until the user chooses their own
  // (the server refuses every other call too, REQ-ACC-006).
  if (user?.must_change_password && location.pathname !== PASSWORD_PATH) return <Navigate to={PASSWORD_PATH} replace />
  return (
    <>
      <div inert={locked || undefined}>{children}</div>
      {locked ? <LockScreen onUnlock={unlock} /> : null}
    </>
  )
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/sign-in" element={<SignInPage />} />
      <Route
        element={
          <RequireSignIn>
            <AppShell />
          </RequireSignIn>
        }
      >
        <Route index element={<HomePage />} />
        <Route path="account/password" element={<ChangePasswordPage />} />
        <Route
          path="reception/register"
          element={
            <RequirePermission permission="patients.view">
              <RegisterPage />
            </RequirePermission>
          }
        />
        <Route
          path="reception/patients"
          element={
            <RequirePermission permission="patients.view">
              <PatientsPage />
            </RequirePermission>
          }
        />
        <Route
          path="reception/appointments"
          element={
            <RequirePermission permission="appointments.view">
              <AppointmentsPage />
            </RequirePermission>
          }
        />
        <Route
          path="reception/followups"
          element={
            <RequirePermission permission="followups.view">
              <FollowUpsPage />
            </RequirePermission>
          }
        />
        <Route
          path="reception/treatments"
          element={
            <RequirePermission permission="journeys.view">
              <TreatmentsPage />
            </RequirePermission>
          }
        />
        <Route
          path="reception/treatments/:journeyId"
          element={
            <RequirePermission permission="journeys.view">
              <JourneyPage />
            </RequirePermission>
          }
        />
        <Route
          path="doctor/patients"
          element={
            <RequirePermission permission="consultations.write">
              <QueuePage />
            </RequirePermission>
          }
        />
        <Route
          path="doctor/consultations/:consultationId"
          element={
            <RequirePermission permission="consultations.view">
              <ConsultationPage />
            </RequirePermission>
          }
        />
        <Route
          path="reception/billing"
          element={
            <RequirePermission permission="billing.view">
              <BillingPage />
            </RequirePermission>
          }
        />
        <Route
          path="reception/billing/new"
          element={
            <RequirePermission permission={['billing.create', 'billing.edit']}>
              <NewProcedureBillPage />
            </RequirePermission>
          }
        />
        <Route
          path="reception/billing/bills/:billId"
          element={
            <RequirePermission permission="billing.view">
              <BillPage />
            </RequirePermission>
          }
        />
        <Route
          path="reception/payments"
          element={
            <RequirePermission permission="billing.view">
              <PaymentsPage />
            </RequirePermission>
          }
        />
        <Route
          path="reception/patients/:patientId/bills"
          element={
            <RequirePermission permission="billing.view">
              <PatientBillsPage />
            </RequirePermission>
          }
        />
        <Route
          path="reception/day-close"
          element={
            <RequirePermission permission="billing.view">
              <DayClosePage />
            </RequirePermission>
          }
        />
        <Route
          path="reception/billing/print/:kind/:id"
          element={
            <RequirePermission permission="billing.print">
              <PrintPage />
            </RequirePermission>
          }
        />
        <Route
          path="doctor/consultations/:consultationId/print"
          element={
            <RequirePermission permission="consultations.view">
              <CaseSheetPage />
            </RequirePermission>
          }
        />
        <Route
          path="reception/patients/:patientId/assessment"
          element={
            <RequirePermission permission="assessments.view">
              <AssessmentFormPage />
            </RequirePermission>
          }
        />
        <Route
          path="reception/assessments/:assessmentId"
          element={
            <RequirePermission permission="assessments.view">
              <AssessmentViewPage />
            </RequirePermission>
          }
        />
        <Route
          path="pharmacy/purchases"
          element={
            <RequirePermission permission="pharmacy.view">
              <PurchasesPage />
            </RequirePermission>
          }
        />
        <Route
          path="pharmacy/purchases/:invoiceId"
          element={
            <RequirePermission permission="pharmacy.view">
              <PurchaseDetailPage />
            </RequirePermission>
          }
        />
        <Route
          path="pharmacy/stock"
          element={
            <RequirePermission permission="pharmacy.view">
              <StockPage />
            </RequirePermission>
          }
        />
        <Route
          path="pharmacy/stock/:tab"
          element={
            <RequirePermission permission="pharmacy.view">
              <StockPage />
            </RequirePermission>
          }
        />
        <Route
          path="pharmacy/suppliers"
          element={
            <RequirePermission permission="pharmacy.view">
              <SuppliersPage />
            </RequirePermission>
          }
        />
        <Route
          path="pharmacy/suppliers/:supplierId"
          element={
            <RequirePermission permission="pharmacy.view">
              <SupplierPage />
            </RequirePermission>
          }
        />
        <Route
          path="admin/settings/checklists"
          element={
            <RequirePermission permission={['checklists.manage', 'admin.settings.view']}>
              <ChecklistsPage />
            </RequirePermission>
          }
        />
        <Route
          path="admin/settings/checklists/:templateId"
          element={
            <RequirePermission permission={['checklists.manage', 'admin.settings.view']}>
              <ChecklistPage />
            </RequirePermission>
          }
        />
        <Route
          path="admin/masters"
          element={
            <RequirePermission permission={['masters.view', 'masters.pharmacy.manage']}>
              <Suspense fallback={<LoadingState label="Loading masters…" />}>
                <MastersPage />
              </Suspense>
            </RequirePermission>
          }
        />
        <Route
          path="admin/users"
          element={
            <RequirePermission permission="admin.users.view">
              <UsersPage />
            </RequirePermission>
          }
        />
        <Route
          path="admin/locations"
          element={
            <RequirePermission permission="admin.branches.view">
              <BranchesPage />
            </RequirePermission>
          }
        />
        <Route
          path="admin/activity"
          element={
            <RequirePermission permission="audit.view">
              <ActivityPage />
            </RequirePermission>
          }
        />
        <Route
          path="admin/settings"
          element={
            <RequirePermission permission="admin.settings.view">
              <SettingsPage />
            </RequirePermission>
          }
        />
        <Route
          path="admin/migration/review"
          element={
            <RequirePermission permission="migration.view">
              <MasterReviewPage />
            </RequirePermission>
          }
        />
        {import.meta.env.DEV ? (
          <Route
            path="dev/ui"
            element={
              <Suspense fallback={<LoadingState />}>
                <GalleryPage />
              </Suspense>
            }
          />
        ) : null}
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}

const queryClient = makeQueryClient()

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  )
}
