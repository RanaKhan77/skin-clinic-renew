/// <reference types="node" />
import { readFileSync } from 'node:fs'

import { describe, expect, it } from 'vitest'

// theme.css is read as text from the frontend folder: the tests turn CSS imports off (css: false).
const theme = readFileSync('src/styles/theme.css', 'utf8')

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

// The case sheet's 'Page x of y' counter is a named page that only a sheet asking for page numbers
// uses; the default page (the A5 OP slip) carries no counter (F-09-V R2).

describe('the page counter prints on the case sheet only', () => {
  const pages = [...theme.matchAll(/@page\s*([\w-]*)\s*\{((?:[^{}]|\{[^{}]*\})*)\}/g)]

  it('no unnamed page rule carries the counter', () => {
    expect(pages.length).toBeGreaterThan(0)
    for (const [, name, body] of pages) if (!name) expect(body).not.toMatch(/counter\(page/)
  })

  it('the counter lives on a named page chosen only by a sheet with page numbers', () => {
    const counted = pages.filter(([, , body]) => /counter\(page/.test(body!))
    expect(counted.map(([, name]) => name)).toEqual(['numbered'])
    expect(theme).toMatch(/:has\(\[data-print-sheet\]\[data-page-numbers\]\)\s*\{\s*page:\s*numbered;/)
  })
})
