/** Case-insensitive match of the search text against any of the given values. */
export function matchesSearch(search: string, ...values: (string | null | undefined)[]): boolean {
  const q = search.trim().toLowerCase()
  if (!q) return true
  return values.some((v) => v?.toLowerCase().includes(q))
}
