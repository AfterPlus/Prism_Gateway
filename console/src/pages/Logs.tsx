import type { LogRow } from '../api'
import { usePoll } from '../usePoll'

export default function Logs({ onUnauthorized }: { onUnauthorized: () => void }) {
  const { data, error } = usePoll<LogRow[]>('/admin/logs?limit=50', onUnauthorized)
  if (error) return <p className="error">{error}</p>
  if (!data) return <p>Loading…</p>
  if (data.length === 0) return <p>No requests yet.</p>

  return (
    <>
      <h2>Recent requests <small>latest {data.length}</small></h2>
      <table>
        <thead>
          <tr><th>Time</th><th>Key</th><th>Asked</th><th>Served by</th><th>Status</th><th>Cache</th>
            <th>Fallback</th><th>Retries</th><th>Latency</th><th>Cost</th><th>Route reason</th></tr>
        </thead>
        <tbody>
          {data.map((r) => (
            <tr key={r.request_id}>
              <td>{new Date(r.time).toLocaleTimeString()}</td>
              <td>{r.team ?? '—'}</td>
              <td>{r.requested_model ?? '—'}</td>
              <td>{r.resolved}</td>
              <td><span className={`pill ${r.status === 'ok' || r.status === 'cache_hit' ? 'good' : 'bad'}`}>{r.status}</span></td>
              <td>{r.cache}</td>
              <td>{r.fallback ? 'yes' : ''}</td>
              <td>{r.retries || ''}</td>
              <td>{r.latency_ms} ms</td>
              <td className="mono">{r.cost_usd}</td>
              <td>{r.route_reason ?? ''}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  )
}
