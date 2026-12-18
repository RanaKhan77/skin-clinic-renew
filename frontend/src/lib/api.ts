// API client. Screens call the API only at the relative path /api/v1 (TR-FE-03).
// The access token lives in memory only (TR-FE-04); the refresh token is an httpOnly cookie the
// screens cannot read. A 401 triggers one silent refresh and one retry.

export const API_BASE = '/api/v1'

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly field: string | null
  readonly requestId: string | null
  /** What the screen must act on, when the server sends it (the possible duplicates of a refused
   *  registration); null otherwise. */
  readonly details: Record<string, unknown> | null

  constructor(
    status: number,
    code: string,
    message: string,
    field: string | null = null,
    requestId: string | null = null,
    details: Record<string, unknown> | null = null,
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.field = field
    this.requestId = requestId
    this.details = details
  }
}

type Session = {
  getToken: () => string | null
  getBranchId: () => number | null
  /** Returns true when a new access token was obtained. */
  refresh: () => Promise<boolean>
  onSignedOut: () => void
}

let session: Session | null = null
export function connectSession(s: Session | null) {
  session = s
}

export type RequestOptions = {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  json?: unknown
  form?: FormData
  /** Request id for create and payment actions, so a repeated click returns the first result (TR-BE-12). */
  idempotencyKey?: string
  signal?: AbortSignal
  /** "blob" for a file answer (an Excel template); default JSON. */
  responseType?: 'json' | 'blob'
  /** Internal: whether a 401 may trigger a refresh and retry. */
  allowRefresh?: boolean
}

const NO_REFRESH = new Set(['/auth/login', '/auth/refresh', '/auth/logout'])

async function toError(res: Response): Promise<ApiError> {
  try {
    const body = (await res.json()) as {
      error?: { code?: string; message?: string; field?: string | null; request_id?: string | null; details?: Record<string, unknown> }
    }
    const e = body.error ?? {}
    return new ApiError(res.status, e.code ?? 'http_error', e.message ?? 'Something went wrong.', e.field ?? null, e.request_id ?? null, e.details ?? null)
  } catch {
    return new ApiError(res.status, 'http_error', res.status >= 500 ? 'The server had a problem. Please try again.' : 'Something went wrong.')
  }
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = options.json || options.form ? 'POST' : 'GET', json, form, idempotencyKey, signal } = options
  const allowRefresh = options.allowRefresh ?? !NO_REFRESH.has(path)
  const headers: Record<string, string> = { Accept: options.responseType === 'blob' ? '*/*' : 'application/json' }
  const token = session?.getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  const branchId = session?.getBranchId()
  if (branchId) headers['X-Branch-Id'] = String(branchId)
  if (json !== undefined) headers['Content-Type'] = 'application/json'
  if (idempotencyKey) headers['Idempotency-Key'] = idempotencyKey

  let res: Response
  try {
    res = await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body: json !== undefined ? JSON.stringify(json) : form,
      credentials: 'same-origin',
      signal,
    })
  } catch (err) {
    if ((err as Error).name === 'AbortError') throw err
    throw new ApiError(0, 'network_error', 'Cannot reach the server. Check the connection and try again.')
  }

  if (res.status === 401 && allowRefresh && session) {
    if (await session.refresh()) return api<T>(path, { ...options, allowRefresh: false })
    session.onSignedOut()
  }
  if (!res.ok) throw await toError(res)
  if (res.status === 204) return undefined as T
  if (options.responseType === 'blob') return (await res.blob()) as T
  return (await res.json()) as T
}

/** Fetches a file from the API and hands it to the browser as a download named ``fileName``. */
export async function downloadFile(path: string, fileName: string): Promise<void> {
  const blob = await api<Blob>(path, { responseType: 'blob' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

/** A new request id for one user action (create, payment). */
export function newRequestId(): string {
  return crypto.randomUUID()
}
