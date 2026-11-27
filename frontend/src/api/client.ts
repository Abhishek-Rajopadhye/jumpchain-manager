import axios from 'axios'

/** The one HTTP client for the whole app (all calls go through the Vite/nginx `/api` proxy). */
export const api = axios.create({ baseURL: '/api' })

/**
 * The most useful message in a failed request: FastAPI's `detail` (a string, or a validation list whose first
 * entry has `msg`), else the fallback. Never throws.
 */
export function errorMessage(e: unknown, fallback: string): string {
  const detail = (e as { response?: { data?: { detail?: unknown } } } | null)?.response?.data?.detail
  if (typeof detail === 'string' && detail) return detail
  if (Array.isArray(detail)) {
    const msg = (detail[0] as { msg?: unknown } | undefined)?.msg
    if (typeof msg === 'string' && msg) return msg
  }
  return fallback
}
