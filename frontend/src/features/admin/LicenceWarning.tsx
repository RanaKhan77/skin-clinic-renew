import { Note } from '../../components/ui/Misc'
import { useLicenceStatus } from './adminApi'

/**
 * REQ-ACC-009: a warning, never a block, when active users or branches exceed the licence. The
 * server sends over_* false while the setting licence.warn_over_limit is off or no limit is set.
 * The warning is extra information, so while it loads or cannot be read nothing is shown.
 */
export function LicenceWarning() {
  const { data } = useLicenceStatus()
  if (!data || (!data.over_users && !data.over_branches)) return null
  const parts: string[] = []
  if (data.over_users) parts.push(`${data.users_active} active users; the licence allows ${data.users_allowed}.`)
  if (data.over_branches)
    parts.push(`${data.branches_active} active branches and locations; the licence allows ${data.branches_allowed}.`)
  return (
    <Note>
      <b>Over the licence. </b>
      <span>{`${parts.join(' ')} Nothing is blocked; ask the licence holder to extend the licence.`}</span>
    </Note>
  )
}
