import type { IconName } from '../ui/Icon'

// The main menu. An entry shows only when the user holds its permission (TR-FE-01); the server
// checks the same permission on every action, so hiding an entry is never the only check.
//
// Each feature adds its screens here, in the groups of the approved prototype:
//   (no title)      Today, Register / search, Patients, Appointments, My patients, queues   F-06..F-15
//   Treatment flow  Procedures to confirm, Follow-ups, Upload report                       F-12, F-16, F-17
//   Money           Invoices & payments, Day close                                         F-11
//   Stock           Stock & expiry, Supplier invoices, Medicine master                     F-14
//   Patients        WhatsApp                                                               F-24
//   Setup           Masters & pricing, Users & roles, Branches & locations, Settings,
//                   Activity history                                                       F-02..F-04, F-21
export type MenuItem = {
  to: string
  label: string
  icon: IconName
  /** Permission code from the server; omitted = every signed-in user. */
  permission?: string
  /** Shown only in the development build. */
  devOnly?: boolean
}
export type MenuGroup = { title: string; items: MenuItem[] }

export const MENU: MenuGroup[] = [
  { title: '', items: [{ to: '/', label: 'Home', icon: 'home' }] },
  {
    title: 'Setup',
    items: [
      { to: '/admin/users', label: 'Users & roles', icon: 'users', permission: 'admin.users.view' },
      { to: '/admin/locations', label: 'Branches & locations', icon: 'pin', permission: 'admin.branches.view' },
      { to: '/admin/activity', label: 'Activity history', icon: 'shield', permission: 'audit.view' },
      { to: '/admin/settings', label: 'Settings', icon: 'gear', permission: 'admin.settings.view' },
    ],
  },
  { title: 'Development', items: [{ to: '/dev/ui', label: 'UI gallery', icon: 'list', devOnly: true }] },
]

export function visibleMenu(can: (permission: string) => boolean, isDev: boolean): MenuGroup[] {
  return MENU.map((g) => ({
    ...g,
    items: g.items.filter((i) => (!i.devOnly || isDev) && (!i.permission || can(i.permission))),
  })).filter((g) => g.items.length > 0)
}
