import { useState, type Dispatch, type FormEvent, type SetStateAction } from 'react'
import { api, channelName, errorMessage, type Channel, type Destination } from './api'

interface Props {
  chats: Destination[]
  setChats: Dispatch<SetStateAction<Destination[]>>
  apiConfigured: Record<Channel, boolean>
}

type Draft = Omit<Destination, 'id'> & { id?: number }
interface WhatsAppGroup {
  id: string
  subject: string
}
const blank: Draft = { name: '', channel: 'whatsapp', kind: 'group', mode: 'share', address: '' }

/** What the address field means for this kind of chat, or null when there's nothing to enter. */
function addressField({ channel, kind, mode }: Draft) {
  if (channel === 'whatsapp') {
    if (kind === 'personal') return { label: 'Phone number with country code', required: true }
    return mode === 'api' ? { label: 'Group ID from the WhatsApp Groups API', required: true } : null
  }
  return mode === 'api'
    ? { label: 'Page-scoped ID (PSID)', required: true }
    : { label: 'Link to the chat (optional)', required: false }
}

function apiNote({ channel, kind }: Draft) {
  if (channel === 'facebook') return 'Works only within 24 hours of the person messaging your Page.'
  return kind === 'group'
    ? 'Works only for groups of up to 8 created through the API by an Official Business Account.'
    : 'Works only within 24 hours of the person messaging your business number.'
}

export default function Chats({ chats, setChats, apiConfigured }: Props) {
  const [draft, setDraft] = useState<Draft>(blank)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [groups, setGroups] = useState<WhatsAppGroup[] | null>(null)

  const address = addressField(draft)
  const apiPossible = draft.channel === 'whatsapp' || draft.kind === 'personal'
  const canLoadGroups =
    draft.channel === 'whatsapp' && draft.kind === 'group' && draft.mode === 'api' && apiConfigured.whatsapp

  const loadGroups = () =>
    run(async () => {
      setGroups((await api<{ groups: WhatsAppGroup[] }>('whatsapp-groups')).groups)
    })

  function pickGroup(id: string) {
    const group = groups?.find((g) => g.id === id)
    if (group) setDraft({ ...draft, address: group.id, name: draft.name || group.subject })
  }

  function change(values: Partial<Draft>) {
    const next = { ...draft, ...values }
    // An address only makes sense for the kind of chat it was typed for.
    if (!('name' in values) && !('address' in values)) next.address = ''
    if (next.channel === 'facebook' && next.kind === 'group') next.mode = 'share'
    setDraft(next)
  }

  async function run(work: () => Promise<void>) {
    setBusy(true)
    setError('')
    try {
      await work()
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    void run(async () => {
      const { id, ...data } = draft
      const saved = id
        ? await api<Destination>(`destinations/${id}`, 'PATCH', data)
        : await api<Destination>('destinations', 'POST', data)
      setChats((all) =>
        [...all.filter((c) => c.id !== saved.id), saved].sort((a, b) => a.name.localeCompare(b.name)),
      )
      setDraft(blank)
    })
  }

  const remove = (chat: Destination) =>
    run(async () => {
      if (!window.confirm(`Remove “${chat.name}” from this app? The chat itself isn't affected.`)) return
      await api(`destinations/${chat.id}`, 'DELETE')
      setChats((all) => all.filter((c) => c.id !== chat.id))
      if (draft.id === chat.id) setDraft(blank)
    })

  return (
    <div className="chats">
      <form className="compose" onSubmit={submit}>
        <h2>{draft.id ? 'Edit chat' : 'Add a chat'}</h2>
        <label>
          Name
          <input
            value={draft.name}
            maxLength={100}
            required
            placeholder="Parish youth group"
            onChange={(e) => change({ name: e.target.value })}
          />
        </label>
        <div className="pair">
          <label>
            App
            <select value={draft.channel} onChange={(e) => change({ channel: e.target.value as Channel })}>
              <option value="whatsapp">WhatsApp</option>
              <option value="facebook">Messenger</option>
            </select>
          </label>
          <label>
            Type
            <select value={draft.kind} onChange={(e) => change({ kind: e.target.value as Draft['kind'] })}>
              <option value="group">Group</option>
              <option value="personal">Personal</option>
            </select>
          </label>
        </div>
        {apiPossible && (
          <label>
            How to send
            <select value={draft.mode} onChange={(e) => change({ mode: e.target.value as Draft['mode'] })}>
              <option value="share">I press send in the chat</option>
              <option value="api">Automatically, through Meta's API</option>
            </select>
          </label>
        )}
        {draft.mode === 'api' && (
          <p className="muted">
            {apiNote(draft)}
            {!apiConfigured[draft.channel] && ' API credentials are not set up on the server yet.'}
          </p>
        )}
        {canLoadGroups && (
          <div className="row">
            <button type="button" disabled={busy} onClick={loadGroups}>
              {groups ? 'Reload groups' : 'Load groups from WhatsApp'}
            </button>
            {groups?.length === 0 && (
              <span className="muted">Your business number has no groups made through the API.</span>
            )}
          </div>
        )}
        {canLoadGroups && !!groups?.length && (
          <label>
            Pick a group
            <select value={groups.some((g) => g.id === draft.address) ? draft.address : ''}
              onChange={(e) => pickGroup(e.target.value)}>
              <option value="" disabled>Choose…</option>
              {groups.map((g) => (
                <option key={g.id} value={g.id}>{g.subject || g.id}</option>
              ))}
            </select>
          </label>
        )}
        {address && (
          <label>
            {address.label}
            <input
              value={draft.address}
              maxLength={300}
              required={address.required}
              onChange={(e) => change({ address: e.target.value })}
            />
          </label>
        )}
        {error && <p className="alert" role="alert">{error}</p>}
        <div className="row">
          <button className="primary" disabled={busy}>{draft.id ? 'Save chat' : 'Add chat'}</button>
          {draft.id && <button type="button" className="quiet" onClick={() => setDraft(blank)}>Cancel</button>}
        </div>
      </form>

      <section>
        <h2>Your chats</h2>
        {chats.length === 0 && <p className="muted">Chats you add appear here.</p>}
        <ul className="list">
          {chats.map((chat) => (
            <li key={chat.id} className="row">
              <p>
                <strong>{chat.name}</strong>
                <small>
                  {channelName[chat.channel]} {chat.kind}, {chat.mode === 'api' ? 'sent automatically' : 'you press send'}
                </small>
              </p>
              <button className="quiet push" disabled={busy} onClick={() => setDraft(chat)}>Edit</button>
              <button className="quiet" disabled={busy} onClick={() => remove(chat)}>Remove</button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
