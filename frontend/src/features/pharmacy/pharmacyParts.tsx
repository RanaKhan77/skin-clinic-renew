import { Badge } from '../../components/ui/Misc'
import { STATUS_LABEL, STATUS_TONE } from './pharmacyApi'

export const InvoiceStatusBadge = ({ status }: { status: string }) => <Badge tone={STATUS_TONE[status] ?? 'grey'}>{STATUS_LABEL[status] ?? status}</Badge>
