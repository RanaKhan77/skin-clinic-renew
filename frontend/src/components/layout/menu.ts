import type { IconName } from '../ui/Icon'

// The main menu. An entry shows only when the user holds its permission (TR-FE-01); the server
// checks the same permission on every action, so hiding an entry is never the only check.
//
// Each feature adds its screens here, in the groups of the approved prototype:
//   (no title)      Today, Register / search, Patients, Appointments, My patients, queues   F-06..F-15
//   Treatment flow  Procedures to confirm, Follow-ups, Upload report                       F-12, F-16, F-17
//   Money           Billing, Payments, Day close                                           F-11
//   Pharmacy        Purchases, Stock, Suppliers (the medicine master stays in Setup)       F-14
//   Patients        WhatsApp                                                               F-24
//   Setup           Masters & pricing, Users & roles, Branches & locations, Settings,
//                   Activity history, Migration                                            F-02..F-05, F-21
export type MenuItem = {
  to: string
  label: string
  icon: IconName
  /** Permission code from the server, or a list meaning any of them; omitted = every signed-in user. */
  permission?: string | string[]
  /** Shown only in the development build. */
  devOnly?: boolean
}
export type MenuGroup = { title: string; items: MenuItem[] }

export const MENU: MenuGroup[] = [
  {
    title: '',
    items: [
      { to: '/', label: 'Home', icon: 'home' },
      // F-06: reception's two screens; the server checks every action again (patients.manage, .close_duplicate).
      { to: '/reception/register', label: 'Register / search', icon: 'plus', permission: 'patients.view' },
      { to: '/reception/patients', label: 'Patients', icon: 'users', permission: 'patients.view' },
      // F-08: the day diary, the lists that go with it, and holidays and leave; the server checks every action again.
      { to: '/reception/appointments', label: 'Appointments', icon: 'cal', permission: 'appointments.view' },
      // F-10: the clinic-wide list of treatment journeys; the server checks every action again.
      { to: '/reception/treatments', label: 'Treatments', icon: 'list', permission: 'journeys.view' },
      // F-09: the doctor's queue of today; the server checks every action again (consultations.write and the own rule).
      { to: '/doctor/patients', label: 'My patients', icon: 'home', permission: 'consultations.write' },
    ],
  },
  {
    // F-16: the follow-up call lists; the server checks every action again (followups.manage, appointments.manage).
    title: 'Treatment flow',
    items: [{ to: '/reception/followups', label: 'Follow-ups', icon: 'clock', permission: 'followups.view' }],
  },
  {
    title: 'Money',
    items: [
      // F-11: bills, payments and the day close; the server checks every action again (billing.*).
      { to: '/reception/billing', label: 'Billing', icon: 'bill', permission: 'billing.view' },
      { to: '/reception/payments', label: 'Payments', icon: 'card', permission: 'billing.view' },
      { to: '/reception/day-close', label: 'Day close', icon: 'clock', permission: 'billing.view' },
    ],
  },
  {
    // F-14: purchases, stock and suppliers at the active branch; the server checks every action again.
    title: 'Pharmacy',
    items: [
      { to: '/pharmacy/purchases', label: 'Purchases', icon: 'file', permission: 'pharmacy.view' },
      { to: '/pharmacy/stock', label: 'Stock', icon: 'box', permission: 'pharmacy.view' },
      { to: '/pharmacy/suppliers', label: 'Suppliers', icon: 'users', permission: 'pharmacy.view' },
    ],
  },
  {
    title: 'Setup',
    items: [
      // F-04: any masters permission opens the screen; the server checks each master's own rule.
      { to: '/admin/masters', label: 'Masters & pricing', icon: 'tag', permission: ['masters.view', 'masters.pharmacy.manage'] },
      { to: '/admin/users', label: 'Users & roles', icon: 'users', permission: 'admin.users.view' },
      { to: '/admin/locations', label: 'Branches & locations', icon: 'pin', permission: 'admin.branches.view' },
      { to: '/admin/activity', label: 'Activity history', icon: 'shield', permission: 'audit.view' },
      { to: '/admin/settings', label: 'Settings', icon: 'gear', permission: 'admin.settings.view' },
      // F-07: Settings › Checklists, the intake checklist builder (no prototype screen; built from the Masters and Settings patterns).
      { to: '/admin/settings/checklists', label: 'Checklists', icon: 'list', permission: ['checklists.manage', 'admin.settings.view'] },
      // F-05: the master review of the migration (no prototype screen; built from the Masters and Settings patterns).
      { to: '/admin/migration/review', label: 'Migration', icon: 'upload', permission: 'migration.view' },
    ],
  },
  { title: 'Development', items: [{ to: '/dev/ui', label: 'UI gallery', icon: 'list', devOnly: true }] },
]

export function visibleMenu(can: (permission: string) => boolean, isDev: boolean): MenuGroup[] {
  return MENU.map((g) => ({
    ...g,
    items: g.items.filter((i) => (!i.devOnly || isDev) && allowed(can, i.permission)),
  })).filter((g) => g.items.length > 0)
}

/** Whether a user may see an entry: no permission, the permission, or any permission of a list. */
export function allowed(can: (permission: string) => boolean, permission: string | string[] | undefined): boolean {
  if (permission === undefined) return true
  return (Array.isArray(permission) ? permission : [permission]).some((p) => can(p))
}
