import { useCallback, useState } from 'react'
import { clearToken, getToken, setToken } from './api'
import type { ProviderRow } from './api'
import { usePoll } from './usePoll'
import Cache from './pages/Cache'
import Logs from './pages/Logs'
import Usage from './pages/Usage'

const PAGES = { usage: 'Usage by key', logs: 'Recent requests', cache: 'Cache hit rate' } as const
type Page = keyof typeof PAGES

function Login({ onDone }: { onDone: () => void }) {
  const [value, setValue] = useState('')
  return (
    <form className="login" onSubmit={(e) => { e.preventDefault(); setToken(value.trim()); onDone() }}>
      <h1>Prism console</h1>
      <p>Enter the admin token. It is kept for this browser tab only.</p>
      <input type="password" placeholder="ADMIN_TOKEN" value={value} onChange={(e) => setValue(e.target.value)} autoFocus />
      <button type="submit" disabled={!value.trim()}>Sign in</button>
    </form>
  )
}

function Providers({ onUnauthorized }: { onUnauthorized: () => void }) {
  const { data } = usePoll<ProviderRow[]>('/admin/providers/health', onUnauthorized)
  return (
    <div className="providers">
      {(data ?? []).map((p) => (
        <span key={p.provider} className={`pill ${p.state === 'closed' ? 'good' : 'bad'}`}>
          {p.provider}: {p.state === 'closed' ? 'healthy' : 'circuit open'}
        </span>
      ))}
    </div>
  )
}

export default function App() {
  const [authed, setAuthed] = useState(() => getToken() !== '')
  const [page, setPage] = useState<Page>('usage')

  const signOut = useCallback(() => { clearToken(); setAuthed(false) }, [])
  if (!authed) return <Login onDone={() => setAuthed(true)} />

  return (
    <div className="app">
      <header>
        <h1>Prism</h1>
        <nav>
          {(Object.keys(PAGES) as Page[]).map((p) => (
            <button key={p} className={p === page ? 'active' : ''} onClick={() => setPage(p)}>{PAGES[p]}</button>
          ))}
        </nav>
        <Providers onUnauthorized={signOut} />
        <button className="link" onClick={signOut}>Sign out</button>
      </header>
      <main>
        {page === 'usage' && <Usage onUnauthorized={signOut} />}
        {page === 'logs' && <Logs onUnauthorized={signOut} />}
        {page === 'cache' && <Cache onUnauthorized={signOut} />}
      </main>
    </div>
  )
}
