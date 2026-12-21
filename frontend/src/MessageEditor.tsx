import { useState, type Dispatch, type ReactNode, type SetStateAction } from 'react'
import { api, channelName, errorMessage, type Delivery, type Destination, type Message } from './api'
import type { Edits } from './App'

export interface EditingProps {
  chats: Destination[]
  edits: Edits
  setEdits: Dispatch<SetStateAction<Edits>>
  onAddChat: () => void
}

interface Props extends EditingProps {
  message: Message
  heading: string
  onChange: (message: Message) => void
  extraAction?: ReactNode
}

export function messageState({ status, deliveries }: Message) {
  if (deliveries.some((d) => d.status === 'failed')) return 'Failed'
  if (deliveries.length && deliveries.every((d) => d.status === 'sent')) return 'Sent'
  if (deliveries.length) return 'Sending'
  return status === 'approved' ? 'Approved' : 'Draft'
}

const SELECTION_KEY = 'selected-chats'

function rememberedSelection(): number[] {
  try {
    const saved = JSON.parse(localStorage.getItem(SELECTION_KEY) ?? '[]')
    return Array.isArray(saved) ? saved : []
  } catch {
    return []
  }
}

export default function MessageEditor(props: Props) {
  const { message, heading, onChange, chats, edits, setEdits, onAddChat, extraAction } = props
  const [selected, setSelected] = useState(rememberedSelection)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')

  const text = edits[message.id] ?? message.body
  const dirty = text !== message.body
  const approved = message.status === 'approved' && !dirty
  const started = new Set(message.deliveries.map((d) => d.destination.id))
  const available = chats.filter((c) => !started.has(c.id))
  const targets = available.filter((c) => selected.includes(c.id))

  function edit(value?: string) {
    setEdits(({ [message.id]: _, ...rest }) =>
      value === undefined || value === message.body ? rest : { ...rest, [message.id]: value },
    )
  }

  function toggle(id: number) {
    const next = selected.includes(id) ? selected.filter((s) => s !== id) : [...selected, id]
    setSelected(next)
    localStorage.setItem(SELECTION_KEY, JSON.stringify(next))
  }

  async function run(label: string, work: () => Promise<unknown>) {
    setBusy(label)
    setError('')
    try {
      await work()
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy('')
    }
  }

  const post = async (path: string, body?: unknown) => {
    const updated = await api<Message>(path, 'POST', body)
    onChange(updated)
    return updated
  }

  async function save() {
    if (!dirty) return message
    const saved = await api<Message>(`messages/${message.id}`, 'PATCH', { body: text })
    onChange(saved)
    edit()
    return saved
  }

  async function approve() {
    const { body } = await save()
    await post(`messages/${message.id}/approve`, { body })
  }

  async function sendAll() {
    if (!approved) await approve()
    for (const chat of targets) {
      await post(`messages/${message.id}/send`, { destination: chat.id })
    }
  }

  return (
    <div className="editor">
      <section className="letter">
        <header>
          <h2>{heading}</h2>
          <p className="muted">
            {approved
              ? `Approved by ${message.approved_by ?? 'a former user'}`
              : dirty
                ? 'Unsaved changes'
                : 'Draft, waiting for your approval'}
          </p>
        </header>
        <textarea
          aria-label="Message text"
          value={text}
          maxLength={20000}
          readOnly={message.locked || !!busy}
          onChange={(e) => edit(e.target.value)}
        />
        <div className="row">
          {dirty && (
            <>
              <button disabled={!!busy || !text.trim()} onClick={() => run('Saving…', save)}>Save draft</button>
              <button className="quiet" disabled={!!busy} onClick={() => edit()}>Discard changes</button>
            </>
          )}
          {message.locked && <p className="muted">Already sent, so the text is locked.</p>}
          {extraAction}
        </div>
      </section>

      <section className="send">
        <h3>Send to</h3>
        {chats.length === 0 && (
          <p className="muted">
            Add a chat first. <button className="link" onClick={onAddChat}>Add a chat</button>
          </p>
        )}
        {available.length > 0 && (
          <ul className="picker">
            {available.map((chat) => (
              <li key={chat.id}>
                <label>
                  <input
                    type="checkbox"
                    checked={selected.includes(chat.id)}
                    disabled={!!busy}
                    onChange={() => toggle(chat.id)}
                  />
                  <span>{chat.name}</span>
                  <small>{channelName[chat.channel]} {chat.kind}</small>
                </label>
              </li>
            ))}
          </ul>
        )}

        <div className="actions">
          {(available.length > 0 || !approved) && (
            <button
              className="primary"
              disabled={!!busy || targets.length === 0 || !text.trim()}
              onClick={() => run('Sending…', sendAll)}
            >
              {approved ? 'Send now' : 'Approve and send now'}
            </button>
          )}
          {!approved && (
            <button disabled={!!busy || !text.trim()} onClick={() => run('Approving…', approve)}>
              Approve for later
            </button>
          )}
          {approved && !message.locked && (
            <button
              className="quiet"
              disabled={!!busy}
              onClick={() => run('Updating…', () => post(`messages/${message.id}/unapprove`))}
            >
              Back to draft
            </button>
          )}
        </div>
        <p className="muted" role="status">{busy}</p>
        {error && <p className="alert" role="alert">{error}</p>}

        {message.deliveries.length > 0 && (
          <ul className="deliveries">
            {message.deliveries.map((delivery) => (
              <DeliveryRow
                key={delivery.id}
                delivery={delivery}
                text={message.body}
                approved={approved}
                busy={!!busy}
                onSent={() => run('Updating…', () => post(`deliveries/${delivery.id}/mark-sent`))}
                onRetry={() =>
                  run('Sending…', () =>
                    post(`messages/${message.id}/send`, { destination: delivery.destination.id }),
                  )
                }
              />
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}

interface RowProps {
  delivery: Delivery
  text: string
  approved: boolean
  busy: boolean
  onSent: () => void
  onRetry: () => void
}

function DeliveryRow({ delivery, text, approved, busy, onSent, onRetry }: RowProps) {
  const { destination, status, share_url, in_progress } = delivery
  const [copied, setCopied] = useState<boolean>()
  const app = channelName[destination.channel]
  const isWhatsApp = destination.channel === 'whatsapp'
  const stalled = status === 'sending' && !in_progress

  // The browser follows the link itself; copying rides along on the same click.
  const copy = () => navigator.clipboard.writeText(text).then(() => setCopied(true), () => setCopied(false))

  return (
    <li>
      <p>
        <strong>{destination.name}</strong>
        <small className={`state ${status}`}>
          <span>
            {status === 'sent'
              ? `Sent ${new Date(delivery.sent_at!).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}`
              : status === 'failed' ? 'Failed'
              : stalled ? 'Interrupted. Check the chat before retrying.'
              : status === 'sending' ? 'Sending…'
              : approved ? 'Ready for you to send' : 'Needs approval again'}
          </span>
        </small>
      </p>
      {delivery.error && <p className="alert">{delivery.error}</p>}
      {share_url && approved && (
        <>
          <div className="row">
            <a className="button primary" href={share_url} target="_blank" rel="noreferrer" onClick={copy}>
              Open {app}
            </a>
            <button disabled={busy} onClick={onSent}>I sent it</button>
          </div>
          <p className="muted">
            {copied === false
              ? 'Copying was blocked. Copy the text from the message box.'
              : isWhatsApp
                ? destination.kind === 'group'
                  ? `Choose “${destination.name}” in WhatsApp, then press send.`
                  : 'The text is filled in. Press send in WhatsApp.'
                : `${copied ? 'Text copied. Paste' : 'Opening copies the text. Paste'} it into the chat and press send.`}
          </p>
        </>
      )}
      {(status === 'failed' || stalled) && !share_url && (
        <button disabled={busy} onClick={onRetry}>Try again</button>
      )}
    </li>
  )
}
