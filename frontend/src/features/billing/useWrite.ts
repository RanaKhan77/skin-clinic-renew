import { api } from '../../lib/api'
import { useRequestId } from '../reception/idempotency'

/** A write to the billing API with one request id per content: a second click on the same content repeats the first
 *  request id, so the server answers once (inv#11). */
export function useWrite() {
  const request = useRequestId()
  return {
    send: <T,>(method: 'POST' | 'PUT', path: string, body: unknown) => api<T>(path, { method, json: body, idempotencyKey: request.idFor({ method, path, body }) }),
    forget: request.forget,
  }
}
