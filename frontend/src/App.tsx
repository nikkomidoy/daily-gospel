import { useEffect, useState, type FormEvent } from 'react'
import { api, errorMessage, type Destination, type Session } from './api'
import Chats from './Chats'
import Messages from './Messages'
import Week from './Week'

const tabs = { week: 'Gospel week', messages: 'Other messages', chats: 'Chats' }
type Tab = keyof typeof tabs

/** Unsaved text by message id, kept here so switching days or tabs never loses it. */
export type Edits = Record<number, string>

export default function App() {
  const [session, setSession] = useState<Session>()
  const [error, setError] = useState('')

  useEffect(() => {
    api<Session>('session').then(setSession, (e) => setError(errorMessage(e)))
  }, [])

  if (error) return <p className="alert page">{error}</p>
  if (!session) return <p className="muted page">Loading…</p>
  if (!session.username) return <Login onLogin={setSession} />
  return <Workspace session={session} />
}

function Login({ onLogin }: { onLogin: (session: Session) => void }) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    setBusy(true)
    try {
      onLogin(await api<Session>('login', 'POST', Object.fromEntries(form)))
    } catch (e) {
      setError(errorMessage(e))
      setBusy(false)
    }
  }

  return (
    <form className="login" onSubmit={submit}>
      <h1>Daily Gospel</h1>
      <label>
        Username
        <input name="username" autoComplete="username" required autoFocus />
      </label>
      <label>
        Password
        <input name="password" type="password" autoComplete="current-password" required />
      </label>
      {error && <p className="alert" role="alert">{error}</p>}
      <button className="primary" disabled={busy}>Sign in</button>
    </form>
  )
}

function Workspace({ session }: { session: Session }) {
  const [tab, setTab] = useState<Tab>('week')
  const [chats, setChats] = useState<Destination[]>([])
  const [edits, setEdits] = useState<Edits>({})
  const [error, setError] = useState('')

  useEffect(() => {
    api<Destination[]>('destinations').then(setChats, (e) => setError(errorMessage(e)))
  }, [])

  const unsaved = Object.keys(edits).length > 0
  useEffect(() => {
    if (!unsaved) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [unsaved])

  async function signOut() {
    try {
      await api('logout', 'POST')
      window.location.reload()
    } catch (e) {
      setError(errorMessage(e))
    }
  }

  const editing = { chats, edits, setEdits, onAddChat: () => setTab('chats') }

  return (
    <div className="page">
      <header className="top">
        <h1>Daily Gospel</h1>
        <nav>
          {(Object.keys(tabs) as Tab[]).map((key) => (
            <button key={key} aria-current={tab === key ? 'page' : undefined} onClick={() => setTab(key)}>
              {tabs[key]}
            </button>
          ))}
        </nav>
        <button className="quiet" onClick={signOut}>Sign out {session.username}</button>
      </header>
      {error && <p className="alert" role="alert">{error}</p>}
      <main>
        {tab === 'week' && <Week {...editing} />}
        {tab === 'messages' && <Messages {...editing} />}
        {tab === 'chats' && (
          <Chats chats={chats} setChats={setChats} apiConfigured={session.api_configured} />
        )}
      </main>
    </div>
  )
}
