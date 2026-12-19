import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { Card, CardBody, CardHead } from '../../components/ui/Card'
import { Hint, PageHeader } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { Tabs } from '../../components/ui/Tabs'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { keys, type AdminUser, type Role } from '../admin/adminApi'
import { BrandingForm } from './BrandingForm'
import { LicenceForm } from './LicenceForm'
import { NumberSeriesTable } from './NumberSeriesTable'
import { PrintHeaderPreview } from './PrintHeaderPreview'
import { SettingItem, type Conflict } from './SettingItem'
import { settingKeys, targetQuery, useAreas, type SettingArea, type SettingEntry, type Target } from './settingsApi'

// Admin › Settings (F-03-T04, Master PRD F-03-T05; PRD req. 11; REQ-SET-002). One tab per Master PRD
// §11 area, in the server's order, in the prototype's look (tab bar, switch and value rows, saves
// automatically). Organisation and print also edits F-02's branding and licence and shows the print
// header; Numbering lists the number series. The server checks every change (inv#3); the screen
// only hides what the user may not change.

const MANAGE = 'admin.settings.manage'

export function SettingsPage() {
  const areas = useAreas()
  const [params] = useSearchParams()
  const list = areas.data ?? []
  const asked = params.get('tab')
  const current = list.find((a) => a.code === asked) ?? list[0]

  return (
    <div className="flex flex-col gap-[18px]">
      <PageHeader
        title="Settings"
        description="Rules that differ between clinics. Changes apply at once and are recorded."
        actions={<Hint>Saves automatically</Hint>}
      />
      {areas.isPending ? (
        <Card>
          <LoadingState label="Loading settings…" />
        </Card>
      ) : areas.isError ? (
        <Card>
          <ErrorState message={areas.error.message} onRetry={() => void areas.refetch()} />
        </Card>
      ) : !current ? (
        <Card>
          <EmptyState title="No settings to show" />
        </Card>
      ) : (
        <>
          <Tabs
            label="Settings sections"
            current={current.code}
            items={list.map((a) => ({ key: a.code, label: a.title, to: `/admin/settings?tab=${a.code}` }))}
          />
          <AreaTab key={current.code} area={current} />
        </>
      )}
    </div>
  )
}

function AreaTab({ area }: { area: SettingArea }) {
  const { can } = useAuth()
  const manage = can(MANAGE)
  return (
    <>
      <AreaSettings area={area} />
      {area.code === 'organisation' ? (
        <>
          <PrintHeaderPreview />
          {manage ? (
            <div className="grid gap-[18px] xl:grid-cols-2">
              <BrandingForm />
              <LicenceForm />
            </div>
          ) : null}
        </>
      ) : null}
      {area.code === 'numbering' ? <NumberSeriesTable canEdit={manage} /> : null}
      {area.code === 'registration' ? (
        <Card aria-labelledby="registration-checklists">
          <CardHead id="registration-checklists" title="Intake checklist" />
          <CardBody>
            <p className="m-0">
              The questions reception asks every new patient are kept in versions, not here. Edit them in{' '}
              <Link to="/admin/settings/checklists">Reception intake checklist</Link>.
            </p>
          </CardBody>
        </Card>
      ) : null}
    </>
  )
}

function AreaSettings({ area }: { area: SettingArea }) {
  const [target, setTarget] = useState<Target>({})
  // Conflict notices by setting and target: kept here, because the reload after a 409 remounts
  // the row (its key holds the version and value) and would drop row state (Verify D1).
  const [conflicts, setConflicts] = useState<Record<string, Conflict>>({})
  const queryKey = settingKeys.list(area.code, target)
  const settings = useQuery({
    queryKey,
    queryFn: () => api<SettingEntry[]>(`/admin/settings?area=${encodeURIComponent(area.code)}${targetQuery(target)}`),
    placeholderData: keepPreviousData,
  })
  const scopes = new Set((settings.data ?? []).map((e) => e.scope))

  return (
    <Card aria-labelledby={`area-${area.code}`}>
      <CardHead id={`area-${area.code}`} title={area.title} />
      <CardBody>
        {scopes.has('branch') || scopes.has('role') || scopes.has('user') ? (
          <TargetPicker scopes={scopes} target={target} onChange={setTarget} />
        ) : null}
        {settings.isPending ? (
          <LoadingState label="Loading settings…" />
        ) : settings.isError ? (
          <ErrorState message={settings.error.message} onRetry={() => void settings.refetch()} />
        ) : settings.data.length === 0 ? (
          <EmptyState title="No settings in this area">
            {area.code === 'numbering' ? 'The number series are listed below.' : 'Settings of this area are added with their features.'}
          </EmptyState>
        ) : (
          <div>
            {settings.data.map((entry) => {
              const id = `${entry.key}${targetQuery(target)}`
              return (
                <SettingItem
                  key={`${entry.key}:${entry.version ?? ''}:${JSON.stringify(entry.value)}:${targetQuery(target)}`}
                  entry={entry}
                  target={target}
                  queryKey={queryKey}
                  conflict={conflicts[id]}
                  onConflict={(next) =>
                    setConflicts((all) => {
                      const rest = { ...all }
                      delete rest[id]
                      return next ? { ...rest, [id]: next } : rest
                    })
                  }
                />
              )
            })}
          </div>
        )}
      </CardBody>
    </Card>
  )
}

/** For branch-, role- and user-scoped settings: whose value the rows show and set. */
function TargetPicker({
  scopes,
  target,
  onChange,
}: {
  scopes: Set<string>
  target: Target
  onChange: (target: Target) => void
}) {
  const { user } = useAuth()
  const roles = useRolesIf(scopes.has('role'))
  const users = useUsersIf(scopes.has('user'))
  const pick = (name: keyof Target, value: string) => onChange({ ...target, [name]: value === '' ? undefined : Number(value) })
  return (
    <div className="mb-2 grid gap-4 md:grid-cols-3">
      {scopes.has('branch') ? (
        <Select
          label="Values for branch"
          hint="Branch settings not set for a branch use the organisation-wide value."
          value={target.branch_id ?? ''}
          onChange={(e) => pick('branch_id', e.target.value)}
          options={[
            { value: '', label: 'Whole organisation' },
            ...(user?.branches ?? []).map((b) => ({ value: b.id, label: `${b.code} · ${b.name}` })),
          ]}
        />
      ) : null}
      {scopes.has('role') ? (
        <Select
          label="Values for role"
          hint={roles.error ? 'Roles cannot be listed with your permissions.' : 'A user with several roles gets the most generous value.'}
          value={target.role_id ?? ''}
          onChange={(e) => pick('role_id', e.target.value)}
          options={[{ value: '', label: 'Choose a role' }, ...(roles.data ?? []).map((r) => ({ value: r.id, label: r.name }))]}
        />
      ) : null}
      {scopes.has('user') ? (
        <Select
          label="Values for user"
          hint={users.error ? 'Users cannot be listed with your permissions.' : undefined}
          value={target.user_id ?? ''}
          onChange={(e) => pick('user_id', e.target.value)}
          options={[{ value: '', label: 'Choose a user' }, ...(users.data ?? []).map((u) => ({ value: u.id, label: u.full_name }))]}
        />
      ) : null}
    </div>
  )
}

// The F-02 lists, read only when a role- or user-scoped setting is on the tab.
function useRolesIf(enabled: boolean) {
  return useQuery({ queryKey: keys.roles, queryFn: () => api<Role[]>('/admin/roles'), enabled })
}
function useUsersIf(enabled: boolean) {
  return useQuery({ queryKey: keys.users, queryFn: () => api<AdminUser[]>('/admin/users'), enabled })
}
