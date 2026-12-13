import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { UsageRow } from '../api'
import { usePoll } from '../usePoll'

export default function Usage({ onUnauthorized }: { onUnauthorized: () => void }) {
  const { data, error } = usePoll<UsageRow[]>('/admin/usage', onUnauthorized)
  if (error) return <p className="error">{error}</p>
  if (!data) return <p>Loading…</p>
  if (data.length === 0) return <p>No billed requests yet.</p>

  // Number() is for drawing the bar only; the table below shows the exact string from the gateway.
  const chart = data.map((r) => ({ team: r.team, cost: Number(r.cost_usd) }))
  const total = data.reduce((sum, r) => sum + Number(r.cost_usd), 0)

  return (
    <>
      <h2>Spend by key <small>total ${total.toFixed(6)}</small></h2>
      <div className="chart">
        <ResponsiveContainer width="100%" height={260}>
          <BarChart data={chart}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey="team" />
            <YAxis tickFormatter={(v) => `$${v}`} width={80} />
            <Tooltip formatter={(v) => `$${Number(v).toFixed(6)}`} />
            <Bar dataKey="cost" fill="#4f6df5" isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <table>
        <thead><tr><th>Key (team)</th><th>Requests</th><th>Tokens</th><th>Cost (USD)</th></tr></thead>
        <tbody>
          {data.map((r) => (
            <tr key={r.team}><td>{r.team}</td><td>{r.requests}</td><td>{r.tokens}</td><td className="mono">{r.cost_usd}</td></tr>
          ))}
        </tbody>
      </table>
    </>
  )
}
