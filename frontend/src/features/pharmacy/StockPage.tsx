import { useNavigate, useParams } from 'react-router'
import { Button } from '../../components/ui/Button'
import { PageHeader } from '../../components/ui/Misc'
import { Tabs } from '../../components/ui/Tabs'
import { useAuth } from '../../lib/authContext'
import { NotFoundPage } from '../home/NotFoundPage'
import { PERMISSION, usePharmacyOptions } from './pharmacyApi'
import { AdjustmentsTab, DeadTab, ExpiryTab, ReorderTab } from './StockLists'
import { StockTab } from './StockTab'

// Pharmacy › Stock (PRD #86 req. 1, 3, 4, 8, 13; prototype "Stock and expiry"): five views, each its own address. The stock is that of
// the active branch; expired batches are never sold; consumables are stocked here and never offered for sale.

const TABS = [
  { key: 'stock', label: 'Stock', to: '/pharmacy/stock' },
  { key: 'expiry', label: 'Expiry', to: '/pharmacy/stock/expiry' },
  { key: 'reorder', label: 'Reorder', to: '/pharmacy/stock/reorder' },
  { key: 'dead', label: 'Dead stock', to: '/pharmacy/stock/dead' },
  { key: 'adjustments', label: 'Adjustments', to: '/pharmacy/stock/adjustments' },
]

export function StockPage() {
  const tab = useParams().tab ?? 'stock'
  const { can } = useAuth()
  const navigate = useNavigate()
  const options = usePharmacyOptions()
  if (!TABS.some((t) => t.key === tab)) return <NotFoundPage />
  return (
    <>
      <PageHeader
        title="Stock"
        description={`By batch at ${options.data?.branch.name ?? 'this branch'} · expired batches are never sold`}
        actions={
          <>
            {can('masters.view') || can('masters.pharmacy.manage') ? <Button onClick={() => void navigate('/admin/masters')}>Medicine master</Button> : null}
            {can(PERMISSION.manage) ? (
              <Button variant="primary" icon="plus" onClick={() => void navigate('/pharmacy/purchases')}>
                Supplier invoice
              </Button>
            ) : null}
          </>
        }
      />
      <Tabs label="Stock views" items={TABS} current={tab} />
      {tab === 'stock' ? <StockTab /> : tab === 'expiry' ? <ExpiryTab /> : tab === 'reorder' ? <ReorderTab /> : tab === 'dead' ? <DeadTab /> : <AdjustmentsTab />}
    </>
  )
}
