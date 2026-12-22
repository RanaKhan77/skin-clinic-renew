import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Checkbox } from '../../components/ui/Checkbox'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Hint, Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError, newRequestId } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { useOptions } from '../masters/mastersApi'
import type { AdminBranch, BranchKind } from './adminApi'

// Add and edit a branch or outside location (F-02-T05; PRD req. 1-2; REQ-ACC-001, REQ-LOC-007).
// As in the prototype, the code cannot change after creation (bill numbers use it). Branches are
// never deleted: unticking Active deactivates one (inv#5).

const KIND_CHOICE: Record<BranchKind, string> = {
  clinic: 'Branch (full clinic, billing)',
  outside_location: 'Outside location (record only)',
}

type Field = 'code' | 'name' | 'kind' | 'address' | 'gstin' | 'state_id' | 'phone' | 'email'

export function BranchForm({
  branch,
  kinds,
  onClose,
  onSaved,
}: {
  branch: AdminBranch | null
  /** Kinds the server allows now (outside locations only while switched on). */
  kinds: BranchKind[]
  onClose: () => void
  onSaved: (branch: AdminBranch) => void
}) {
  const [requestId] = useState(newRequestId)
  const [code, setCode] = useState(branch?.code ?? '')
  const [name, setName] = useState(branch?.name ?? '')
  const [kind, setKind] = useState<BranchKind>(branch?.kind ?? 'clinic')
  const [address, setAddress] = useState(branch?.address ?? '')
  const [gstin, setGstin] = useState(branch?.gstin ?? '')
  const [stateId, setStateId] = useState(branch?.state_id ? String(branch.state_id) : '')
  const [phone, setPhone] = useState(branch?.phone ?? '')
  const [email, setEmail] = useState(branch?.email ?? '')
  const [active, setActive] = useState(branch?.is_active ?? true)
  const [errors, setErrors] = useState<Partial<Record<Field, string>>>({})
  const [error, setError] = useState<string | null>(null)
  // The branch's state decides the GST split of supplier invoices (F-14, decision 13). Its choices are the States master, which
  // the masters screens read: a user without that access is told where the states come from.
  const { can } = useAuth()
  const mayListStates = can('masters.view') || can('masters.pharmacy.manage')
  const states = useOptions('states', mayListStates)

  // An existing record keeps its own kind among the choices, even if that kind is now switched off.
  const kindChoices = branch && !kinds.includes(branch.kind) ? [branch.kind, ...kinds] : kinds

  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      branch
        ? api<AdminBranch>(`/admin/branches/${branch.id}`, { method: 'PATCH', json: { ...body, version: branch.version } })
        : api<AdminBranch>('/admin/branches', { json: body, idempotencyKey: requestId }),
    onSuccess: onSaved,
    onError: (err) => {
      if (err instanceof ApiError && err.field && ['code', 'name', 'kind', 'address', 'gstin', 'state_id', 'phone', 'email'].includes(err.field))
        setErrors({ [err.field]: err.message })
      else setError(err instanceof ApiError ? err.message : String(err))
    },
  })

  const submit = () => {
    setError(null)
    const found: Partial<Record<Field, string>> = {}
    if (!code.trim()) found.code = 'Enter the code'
    if (!name.trim()) found.name = 'Enter the name'
    setErrors(found)
    if (Object.keys(found).length > 0) return
    const common = {
      name: name.trim(),
      address: address.trim() || null,
      gstin: gstin.trim().toUpperCase() || null,
      phone: phone.trim() || null,
      email: email.trim() || null,
    }
    if (branch) {
      const changedState = stateId !== (branch.state_id ? String(branch.state_id) : '')
      save.mutate({ ...common, ...(kind !== branch.kind ? { kind } : {}), ...(changedState ? { state_id: stateId ? Number(stateId) : null } : {}), is_active: active })
    } else {
      save.mutate({ code: code.trim().toUpperCase(), ...common, kind, ...(stateId ? { state_id: Number(stateId) } : {}) })
    }
  }

  return (
    <SidePanel
      title={branch ? `Edit location · ${branch.name}` : 'New branch or location'}
      onClose={onClose}
      footer={
        <>
          <PanelCancel>Cancel</PanelCancel>
          <Button variant="primary" busy={save.isPending} onClick={submit}>
            Save
          </Button>
        </>
      }
    >
      <form
        noValidate
        className="grid gap-4 md:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        {error ? (
          <div className="md:col-span-2">
            <Note tone="error">{error}</Note>
          </div>
        ) : null}
        <TextField
          label="Code (on bill numbers)"
          required
          readOnly={!!branch}
          maxLength={20}
          autoCapitalize="characters"
          value={code}
          onChange={(e) => setCode(e.target.value)}
          error={errors.code}
        />
        <TextField label="Name" required value={name} onChange={(e) => setName(e.target.value)} error={errors.name} />
        <Select
          label="Kind"
          className="md:col-span-2"
          value={kind}
          onChange={(e) => setKind(e.target.value as BranchKind)}
          error={errors.kind}
          options={kindChoices.map((k) => ({ value: k, label: KIND_CHOICE[k] ?? k }))}
        />
        <TextField label="GSTIN" maxLength={15} value={gstin} onChange={(e) => setGstin(e.target.value)} error={errors.gstin} />
        {mayListStates ? (
          <Select
            label="State (decides the GST split on purchases)"
            className="md:col-span-2"
            value={stateId}
            error={errors.state_id}
            hint={states.isError ? 'The states could not be loaded.' : undefined}
            onChange={(e) => setStateId(e.target.value)}
            options={[{ value: '', label: '—' }, ...(states.data?.items ?? []).map((r) => ({ value: r.id, label: String(r.values.name ?? r.id) }))]}
          />
        ) : (
          <Hint className="md:col-span-2">States are listed for users who may view Masters. Ask an administrator to set this branch&apos;s state; it decides the GST split on purchases.</Hint>
        )}
        <TextField label="Phone" type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} error={errors.phone} />
        <TextField label="Email" type="email" className="md:col-span-2" value={email} onChange={(e) => setEmail(e.target.value)} error={errors.email} />
        <TextField label="Address" className="md:col-span-2" value={address} onChange={(e) => setAddress(e.target.value)} error={errors.address} />
        {branch ? (
          <Checkbox
            className="md:col-span-2"
            label="Active (untick to deactivate; no new visits there; history is kept)"
            checked={active}
            onChange={(e) => setActive(e.target.checked)}
          />
        ) : null}
        <Hint className="md:col-span-2">
          {branch ? 'The code cannot change after creation: bill numbers use it.' : 'Departments are added from the list once the branch is saved.'}
        </Hint>
      </form>
    </SidePanel>
  )
}
