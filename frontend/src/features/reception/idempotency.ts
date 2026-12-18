import { useRef } from 'react'
import { newRequestId } from '../../lib/api'

/**
 * One request id per submitted content: a second click on the same content (after a failure, or a
 * double click) repeats the first request id, so the server answers once; changed content gets a
 * new id (inv#11, TR-BE-12).
 */
export function useRequestId() {
  const last = useRef<{ content: string; id: string } | null>(null)
  return {
    idFor(content: unknown): string {
      const text = JSON.stringify(content)
      if (last.current?.content !== text) last.current = { content: text, id: newRequestId() }
      return last.current.id
    },
    forget() {
      last.current = null
    },
  }
}
