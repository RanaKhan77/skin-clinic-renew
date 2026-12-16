import { useState } from 'react'
import { Card, CardBody, CardHead } from '../../components/ui/Card'
import { Hint } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { useAuth } from '../../lib/authContext'
import { usePrintHeader } from './settingsApi'

// The print header of a branch as later prints take it (F-03-T03; REQ-PRT-002): name, logo and
// header lines from the branding (the branch's, else the organisation's), the rest from the branch.
// Read only here: each field is edited where it lives (branding below, the branch on Branches and
// locations), so nothing is stored twice.

export function PrintHeaderPreview() {
  const { user, branch } = useAuth()
  const branches = user?.branches ?? []
  const [branchId, setBranchId] = useState<number | null>(branch?.id ?? branches[0]?.id ?? null)
  const header = usePrintHeader(branchId)

  return (
    <Card aria-labelledby="print-header-title">
      <CardHead id="print-header-title" title="Print header preview" />
      <CardBody className="grid gap-4 md:grid-cols-[minmax(0,260px)_minmax(0,1fr)]">
        <div className="flex flex-col gap-2">
          <Select
            label="Print header of branch"
            value={branchId ?? ''}
            onChange={(e) => setBranchId(Number(e.target.value))}
            options={branches.map((b) => ({ value: b.id, label: `${b.code} · ${b.name}` }))}
          />
          <Hint>Name, logo and header lines come from the branding; address, phone, email, GSTIN and drug licence from the branch (Branches & locations).</Hint>
        </div>
        {header.isPending ? (
          <LoadingState label="Loading the header…" />
        ) : header.isError ? (
          <ErrorState message={header.error.message} onRetry={() => void header.refetch()} />
        ) : (
          <div className="flex flex-col gap-0.5">
            <b>{header.data.name}</b>
            {header.data.header_lines.map((line, i) => (
              <span key={i}>{line}</span>
            ))}
            {header.data.address ? <span>{header.data.address}</span> : null}
            <Hint>
              {[
                header.data.phone ? `Phone ${header.data.phone}` : null,
                header.data.email ? `Email ${header.data.email}` : null,
                header.data.gstin ? `GSTIN ${header.data.gstin}` : null,
                header.data.drug_licence_numbers ? `Drug licence ${header.data.drug_licence_numbers}` : null,
              ]
                .filter(Boolean)
                .join(' · ') || 'No branch contact details yet.'}
            </Hint>
            <Hint>{header.data.logo_file_id ? 'Logo: set' : 'Logo: none'}</Hint>
          </div>
        )}
      </CardBody>
    </Card>
  )
}
