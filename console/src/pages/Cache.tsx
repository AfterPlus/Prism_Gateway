import type { CacheRow } from '../api'
import { usePoll } from '../usePoll'

export default function Cache({ onUnauthorized }: { onUnauthorized: () => void }) {
  const { data, error } = usePoll<CacheRow[]>('/admin/cache/stats', onUnauthorized)
  if (error) return <p className="error">{error}</p>
  if (!data) return <p>Loading…</p>
  if (data.length === 0) return <p>No cache activity yet.</p>

  return (
    <>
      <h2>Cache hit rate</h2>
      <div className="cards">
        {data.map((r) => (
          <div className="card" key={r.team}>
            <div className="card-label">{r.team}</div>
            <div className="card-value">{(r.hit_rate * 100).toFixed(1)}%</div>
            <div className="card-sub">{r.hits} hits · {r.misses} misses</div>
          </div>
        ))}
      </div>
      <p className="note">Streaming requests skip the cache and are counted as misses.</p>
    </>
  )
}
