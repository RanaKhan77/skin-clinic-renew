import { describe, expect, it } from 'vitest'

// The look lives only in theme.css and the shared components (CLAUDE.md UI standard; inv#13).
// Screens may lay things out (flex, grid, gap, margin, padding, width limits, alignment) but set
// no colour, border, radius, shadow, font or size of their own. The UI gallery (features/dev) is
// a development page that shows the components and is left out. Verify repair R5.

const screens = import.meta.glob(['./**/*.tsx', '!./**/*.test.tsx', '!./dev/**'], {
  query: '?raw',
  import: 'default',
  eager: true,
}) as Record<string, string>

const LOOK =
  /^(bg-|text-(?!(left|right|center|justify|start|end)$)|border|rounded|shadow|font-|leading-|tracking-|ring|outline|from-|via-|to-|opacity-|size-|[hw]-(\d|\[|px$))/

/** The quoted class strings of every className attribute in a file. */
function classStrings(source: string): string[] {
  const found: string[] = []
  let at = source.indexOf('className=')
  while (at !== -1) {
    let i = at + 'className='.length
    let value = ''
    if (source[i] === '"') {
      value = source.slice(i, source.indexOf('"', i + 1) + 1)
    } else if (source[i] === '{') {
      let depth = 0
      for (; i < source.length; i++) {
        if (source[i] === '{') depth++
        else if (source[i] === '}' && --depth === 0) break
      }
      value = source.slice(at + 'className='.length, i + 1)
    }
    for (const m of value.matchAll(/"([^"]*)"|'([^']*)'|`([^`]*)`/g)) {
      found.push((m[1] ?? m[2] ?? m[3] ?? '').replace(/\$\{[^}]*\}/g, ' '))
    }
    at = source.indexOf('className=', at + 1)
  }
  return found
}

function lookClasses(source: string): string[] {
  return classStrings(source)
    .flatMap((s) => s.split(/\s+/))
    .filter(Boolean)
    .map((token) => token.split(':').pop() ?? token)
    .filter((token) => LOOK.test(token))
}

describe('screens carry no look of their own', () => {
  it('finds the screens', () => {
    expect(Object.keys(screens).length).toBeGreaterThan(5)
  })

  it('recognises look classes and lets layout through', () => {
    expect(lookClasses('<div className="rounded-card border border-line">')).toEqual(['rounded-card', 'border', 'border-line'])
    expect(lookClasses('<tr className="hover:bg-row-hover">')).toEqual(['bg-row-hover'])
    expect(lookClasses("<p className={x ? 'text-muted' : `mt-1 ${y}`}>")).toEqual(['text-muted'])
    expect(lookClasses('<div className="grid w-full max-w-xl gap-4 md:col-span-2 text-center p-6">')).toEqual([])
  })

  it.each(Object.keys(screens))('%s sets no colour, border, radius, shadow, font or size', (path) => {
    expect(lookClasses(screens[path]!)).toEqual([])
  })
})
