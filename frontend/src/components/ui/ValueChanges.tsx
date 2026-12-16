import { tableClass, tdClass, thClass } from './DataTable'

type Values = Record<string, unknown> | null

function show(value: unknown): string {
  if (value === undefined || value === null || value === '') return '—'
  return typeof value === 'string' ? value : JSON.stringify(value)
}

/** The fields of a recorded change with their values before and after (activity history). */
export function ValueChanges({ label, before, after }: { label: string; before: Values; after: Values }) {
  const fields = [...new Set([...Object.keys(before ?? {}), ...Object.keys(after ?? {})])].sort()
  if (fields.length === 0) return <p className="m-0 text-[12.5px] text-muted">No values were recorded.</p>
  return (
    <div className="relative overflow-x-auto rounded-control border border-line bg-card">
      <table aria-label={label} className={tableClass}>
        <thead>
          <tr>
            <th scope="col" className={`${thClass} text-left`}>Field</th>
            <th scope="col" className={`${thClass} text-left`}>Before</th>
            <th scope="col" className={`${thClass} text-left`}>After</th>
          </tr>
        </thead>
        <tbody>
          {fields.map((f) => (
            <tr key={f} className="[&:last-child>td]:border-b-0">
              <th scope="row" className={`${tdClass} text-left font-mono text-[12.5px] font-medium text-muted`}>
                {f}
              </th>
              <td className={`${tdClass} break-all text-rose`}>{show(before?.[f])}</td>
              <td className={`${tdClass} break-all text-green`}>{show(after?.[f])}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
