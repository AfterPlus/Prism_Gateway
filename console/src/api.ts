// The admin token lives in sessionStorage only: it is never written into the built files.
const KEY = 'prism-admin-token'

export const getToken = () => sessionStorage.getItem(KEY) ?? ''
export const setToken = (t: string) => sessionStorage.setItem(KEY, t)
export const clearToken = () => sessionStorage.removeItem(KEY)

export class Unauthorized extends Error {}

export async function api<T>(path: string): Promise<T> {
  const res = await fetch(path, { headers: { Authorization: `Bearer ${getToken()}` } })
  if (res.status === 401) throw new Unauthorized('Wrong or missing admin token')
  if (!res.ok) throw new Error(`${path} failed (${res.status})`)
  return res.json()
}

// Shapes returned by the gateway's /admin endpoints. Money stays a string so it matches the cost headers exactly.
export type UsageRow = { team: string; requests: number; cost_usd: string; tokens: number }
export type LogRow = {
  request_id: string; team: string | null; time: string; requested_model: string | null
  resolved: string; status: string; cache: string; fallback: boolean; route_reason: string | null
  retries: number; latency_ms: number; cost_usd: string; tokens: number
}
export type CacheRow = { team: string; hits: number; misses: number; hit_rate: number }
export type ProviderRow = { provider: string; state: 'open' | 'closed' }
