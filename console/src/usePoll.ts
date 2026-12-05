import { useEffect, useState } from 'react'
import { api, Unauthorized } from './api'

// Fetch a path now and every `ms` milliseconds. Calls onUnauthorized if the token is rejected.
export function usePoll<T>(path: string, onUnauthorized: () => void, ms = 5000) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let alive = true
    const load = () =>
      api<T>(path)
        .then((d) => { if (alive) { setData(d); setError('') } })
        .catch((e) => {
          if (e instanceof Unauthorized) onUnauthorized()
          else if (alive) setError(String(e.message ?? e))
        })
    load()
    const id = setInterval(load, ms)
    return () => { alive = false; clearInterval(id) }
  }, [path, ms, onUnauthorized])

  return { data, error }
}
