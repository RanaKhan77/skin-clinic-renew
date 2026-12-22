import { useEffect, useId, useState } from 'react'
import { Link, NavLink, Outlet } from 'react-router'
import { useAuth } from '../../lib/authContext'
import { Button } from '../ui/Button'
import { Icon } from '../ui/Icon'
import { Avatar, BrandMark, Note } from '../ui/Misc'
import { visibleMenu } from './menu'
import { NotificationBell } from './NotificationBell'

// App shell from the approved prototype: left menu + top bar + content.
// Desktop (1280 px and wider): full menu. Tablet (768 to 1279 px): icon rail.
// Mobile (below 768 px): one-row top bar; the menu opens as a panel below it.
export function AppShell() {
  const { user, branch, can } = useAuth()
  const [open, setOpen] = useState(false)
  const sideId = useId()
  const menuButtonId = useId()
  const close = () => setOpen(false)

  // Escape closes the mobile menu and returns focus to its button.
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      setOpen(false)
      document.getElementById(menuButtonId)?.focus()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open, menuButtonId])

  useAccent(user?.branding.accent_colour ?? null)

  const groups = visibleMenu(can, import.meta.env.DEV)
  if (!user) return null
  const brandName = user.branding.display_name || 'Renew Aesthetics'

  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <a
        href="#content"
        className="absolute -left-[9999px] z-50 rounded-control bg-card px-3 py-2 focus:left-3 focus:top-3"
      >
        Skip to content
      </a>
      <nav
        id={sideId}
        aria-label="Main menu"
        className={`${open ? 'block' : 'hidden'} fixed inset-x-0 top-14 bottom-0 z-20 overflow-y-auto border-t border-side-line bg-side px-3 pt-4 pb-6 text-side-text shadow-lg md:sticky md:inset-auto md:z-auto md:flex-none md:border-t-0 md:shadow-none md:top-0 md:block md:h-screen md:w-[76px] md:border-r md:border-side md:border-b-0 md:px-2.5 xl:w-[236px] xl:px-3`}
      >
        <NavLink to="/" onClick={close} className="flex items-center gap-2.5 px-2 pt-1 pb-3.5 text-side-text no-underline focus-visible:outline-side-text md:justify-center xl:justify-start">
          {user.branding.logo_url ? (
            <img
              src={user.branding.logo_url}
              alt={`${brandName} logo`}
              className="h-[34px] w-[34px] flex-none rounded-[9px] object-contain"
            />
          ) : (
            <BrandMark onMenu />
          )}
          <span className="md:hidden xl:inline">
            <b className="block text-[14.5px]">{brandName}</b>
            <span className="text-[12px] text-side-muted">{branch ? `${branch.name} · ${branch.code}` : 'No branch'}</span>
          </span>
        </NavLink>
        {groups.map((g) => (
          <div key={g.title || 'main'} className="mt-3.5">
            {g.title ? (
              <p className="mx-2 mt-0 mb-1 text-[11.5px] font-semibold tracking-[.05em] text-side-muted uppercase md:hidden xl:block">
                {g.title}
              </p>
            ) : null}
            {g.items.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === '/' || item.to === '/admin/settings'}
                title={item.label}
                onClick={close}
                className={({ isActive }) =>
                  `relative flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[14px] no-underline focus-visible:outline-side-text transition-colors md:justify-center md:p-2.5 xl:justify-start xl:px-2.5 xl:py-2 ${
                    isActive
                      ? 'bg-side-on font-semibold text-white before:absolute before:top-2 before:bottom-2 before:-left-3 before:w-[3px] before:rounded-r before:bg-side-accent md:before:-left-2.5 xl:before:-left-3'
                      : 'text-side-text hover:bg-side-hover'
                  }`
                }
              >
                <Icon name={item.icon} />
                <span className="md:sr-only xl:not-sr-only">{item.label}</span>
              </NavLink>
            ))}
          </div>
        ))}
      </nav>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-line bg-card px-4 md:px-7">
          <Button
            size="sm"
            icon="menu"
            id={menuButtonId}
            className="md:hidden"
            aria-controls={sideId}
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
          >
            Menu
          </Button>
          <div className="ml-auto flex min-w-0 items-center gap-2 text-[13px] text-muted md:gap-3">
            <BranchPicker />
            <NotificationBell />
            <UserMenu />
          </div>
        </header>
        <main id="content" tabIndex={-1} className="flex flex-col gap-[18px] p-4 pb-10 outline-none md:px-7 md:pt-[22px]">
          {user.must_change_password ? <PasswordNotice /> : null}
          <Outlet />
        </main>
      </div>
    </div>
  )
}

function BranchPicker() {
  const { user, branch, setBranch } = useAuth()
  const id = useId()
  if (!user || user.branches.length < 2) return null
  return (
    <span className="flex min-w-0 items-center gap-1.5">
      <label htmlFor={id} className="sr-only md:not-sr-only">
        Branch
      </label>
      <select
        id={id}
        value={branch?.id ?? ''}
        onChange={(e) => setBranch(Number(e.target.value))}
        className="h-[34px] w-full max-w-[170px] min-w-0 rounded-control border border-accent bg-accent-soft px-2 font-semibold text-accent-dark md:w-auto md:max-w-none"
      >
        {user.branches.map((b) => (
          <option key={b.id} value={b.id}>
            {b.name} · {b.code}
          </option>
        ))}
      </select>
    </span>
  )
}

function UserMenu() {
  const { user, signOut } = useAuth()
  const [busy, setBusy] = useState(false)
  if (!user) return null
  return (
    <>
      <span className="flex-none">
        <Avatar name={user.full_name} />
      </span>
      <span className="hidden max-w-[220px] truncate md:inline">{user.full_name}</span>
      <Link
        to="/account/password"
        aria-label="Change password"
        title="Change password"
        className="inline-flex h-[34px] items-center gap-1.5 rounded-control px-2 text-[13px] font-medium text-accent-dark no-underline hover:bg-bg"
      >
        <Icon name="lock" className="h-4 w-4" />
        <span aria-hidden="true" className="hidden xl:inline">
          Password
        </span>
      </Link>
      <Button
        size="sm"
        variant="ghost"
        icon="logout"
        busy={busy}
        aria-label="Sign out"
        onClick={async () => {
          setBusy(true)
          await signOut()
        }}
      >
        <span aria-hidden="true" className="hidden md:inline">
          Sign out
        </span>
      </Button>
    </>
  )
}

function PasswordNotice() {
  return (
    <Note>
      Please change your password. An administrator has asked for a new one at your next sign-in.{' '}
      <Link to="/account/password" className="font-semibold">
        Change it now
      </Link>
    </Note>
  )
}

const ACCENT = /^#[0-9a-f]{6}$/i

/** The clinic's accent colour from the branding, applied as the theme's --accent variable;
 *  theme.css derives the dark and soft shades from it. Anything but #RRGGBB is ignored. */
function useAccent(colour: string | null) {
  useEffect(() => {
    if (!colour || !ACCENT.test(colour)) return
    const root = document.documentElement
    root.style.setProperty('--accent', colour)
    root.setAttribute('data-accent', '')
    return () => {
      root.style.removeProperty('--accent')
      root.removeAttribute('data-accent')
    }
  }, [colour])
}
