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

// Contrast of the Navy + teal look (#108, WCAG AA): text 4.5:1, controls and marks 3:1.

function token(name: string): string {
  const m = theme.match(new RegExp(`--color-${name}:\\s*(?:var\\(--[\\w-]+,\\s*)?(#[0-9a-fA-F]{6})`))
  if (!m) throw new Error(`token ${name} not found`)
  return m[1]!
}

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  }) as [number, number, number]
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number]
  return (hi + 0.05) / (lo + 0.05)
}

describe('the Navy + teal look meets WCAG AA', () => {
  const text: [string, string][] = [
    ['side-text', 'side'],
    ['side-text', 'side-hover'],
    ['side-muted', 'side'],
    ['side-text', 'side-on'],
    ['heading', 'bg'],
    ['heading', 'card'],
    ['text', 'bg'],
    ['muted', 'bg'],
    ['muted', 'card'],
    ['accent-dark', 'card'],
    ['accent-dark', 'bg'],
  ]
  it.each(text)('text %s on %s is at least 4.5:1', (fg, bg) => {
    expect(contrast(token(fg), token(bg))).toBeGreaterThanOrEqual(4.5)
  })

  it('white button text on the teal accent is at least 4.5:1', () => {
    expect(contrast('#ffffff', token('accent'))).toBeGreaterThanOrEqual(4.5)
  })

  it('white text on the active menu item is at least 4.5:1', () => {
    expect(contrast('#ffffff', token('side-on'))).toBeGreaterThanOrEqual(4.5)
  })

  it('the menu accent mark stands out from the menu by at least 3:1', () => {
    expect(contrast('#14b8a6', token('side'))).toBeGreaterThanOrEqual(3)
  })
})

// Prints keep their black-on-white sheet (#108 AC4): the heading colour of the screens does not reach a
// print sheet, and the page ground is white on paper.

describe('print sheets are untouched by the new look', () => {
  it('a print sheet resets the heading colour to the text colour', () => {
    expect(theme).toMatch(/\[data-print-sheet\]\s*:is\(h1,\s*h2,\s*h3\)\s*\{\s*color:\s*var\(--color-text\);/)
  })
  it('the print page ground is white', () => {
    expect(theme).toMatch(/@media print\s*\{[^}]*\{[^}]*\}\s*body\s*\{\s*background:\s*#fff;/)
  })
  it('no menu token is used by a print rule', () => {
    const printBlock = theme.slice(theme.indexOf('@media print'), theme.indexOf('/* A print sheet keeps'))
    expect(printBlock).not.toMatch(/side|heading/)
  })
})

// A clinic's own accent colour (branding) still shows on the navy menu: the menu's accent is that colour
// lightened, so even a dark accent keeps 3:1 against the menu (#108 review F5).

function mix(hex: string, white: number): string {
  const c = [1, 3, 5].map((i) => Math.round(parseInt(hex.slice(i, i + 2), 16) * (1 - white) + 255 * white))
  return '#' + c.map((v) => v.toString(16).padStart(2, '0')).join('')
}

describe('the menu accent for a clinic colour', () => {
  const rule = theme.match(/:root\[data-accent\]\s*\{[^}]*--color-side-accent:\s*color-mix\(in srgb,\s*var\(--accent\)\s*(\d+)%,\s*white\)/)
  it('is a lightened mix of the accent', () => {
    expect(rule).not.toBeNull()
  })
  it.each(['#0f766e', '#3a7d5c', '#000000', '#7a1230'])('stays at least 3:1 on the menu for the accent %s', (accent) => {
    const keep = Number(rule![1]) / 100
    expect(contrast(mix(accent, 1 - keep), token('side'))).toBeGreaterThanOrEqual(3)
  })
})
