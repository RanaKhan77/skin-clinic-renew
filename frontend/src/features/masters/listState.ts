import { useState } from 'react'
import type { FilterChip } from '../../components/ui/FilterBar'
import { PAGE_SIZE, useRows, type MasterMeta, type Status } from './mastersApi'

/** The search, status filter and page of one master's list; the server filters and pages. */
export function useListState(meta: MasterMeta) {
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState<Status>('all')
  const [page, setPage] = useState(1)
  const rows = useRows(meta.key, search, status, (page - 1) * PAGE_SIZE)
  const { active, inactive } = meta.counts
  const chips: FilterChip[] = [
    { value: 'all', label: 'All', count: active + inactive },
    { value: 'active', label: 'Active', count: active },
    { value: 'inactive', label: 'Inactive', count: inactive },
  ]
  return {
    rows,
    search,
    status,
    page,
    chips,
    filtered: search.trim() !== '' || status !== 'all',
    onSearch: (value: string) => {
      setSearch(value)
      setPage(1)
    },
    onFilter: (value: string) => {
      setStatus(value as Status)
      setPage(1)
    },
    setPage,
  }
}
