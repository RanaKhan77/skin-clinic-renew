import { MoneyText } from './MoneyText'

export type TotalsLine = { label: string; value: string | null | undefined; note?: string }

/** Labelled money lines with a total under them (the totals of an invoice). The amounts are the server's; the
 *  panel adds nothing up. */
export function TotalsPanel({
  label,
  lines,
  total,
}: {
  label: string
  lines: TotalsLine[]
  total: { label: string; value: string | null | undefined }
}) {
  return (
    <fieldset aria-label={label} className="m-0 min-w-[260px] rounded-control border border-line-soft bg-bg px-3.5 py-3">
      <dl className="m-0 grid grid-cols-[1fr_auto] gap-x-6 gap-y-1">
        {lines.map((l) => (
          <div key={l.label} className="col-span-2 grid grid-cols-subgrid">
            <dt className="text-muted">
              {l.label}
              {l.note ? <span className="ml-2 text-[12px] text-faint">{l.note}</span> : null}
            </dt>
            <dd className="m-0 text-right">
              <MoneyText value={l.value} />
            </dd>
          </div>
        ))}
        <div className="col-span-2 mt-1 grid grid-cols-subgrid border-t border-line pt-1.5">
          <dt className="font-semibold">{total.label}</dt>
          <dd className="m-0 text-right font-semibold">
            <MoneyText value={total.value} />
          </dd>
        </div>
      </dl>
    </fieldset>
  )
}
