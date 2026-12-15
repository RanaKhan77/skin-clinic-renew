import { useEffect, useState } from 'react'

const EVENTS = ['pointerdown', 'keydown', 'wheel', 'touchstart'] as const

/** True after `minutes` without keyboard, mouse or touch input (TR-FE-13 screen lock). */
export function useIdle(minutes: number, enabled: boolean): [boolean, () => void] {
  const [idle, setIdle] = useState(false)
  useEffect(() => {
    if (!enabled || minutes <= 0) return
    let timer = window.setTimeout(() => setIdle(true), minutes * 60_000)
    const reset = () => {
      window.clearTimeout(timer)
      timer = window.setTimeout(() => setIdle(true), minutes * 60_000)
    }
    EVENTS.forEach((e) => window.addEventListener(e, reset, { passive: true }))
    return () => {
      window.clearTimeout(timer)
      EVENTS.forEach((e) => window.removeEventListener(e, reset))
    }
  }, [minutes, enabled, idle])
  return [idle, () => setIdle(false)]
}
