import { useEffect, useState, type FormEvent } from 'react'
import { api, errorMessage, type Message } from './api'
import MessageEditor, { messageState, type EditingProps } from './MessageEditor'

/** Messages that aren't the gospel: announcements, reminders and so on. */
export default function Messages(props: EditingProps) {
  const [messages, setMessages] = useState<Message[]>()
  const [openId, setOpenId] = useState<number>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api<Message[]>('messages').then(setMessages, (e) => setError(errorMessage(e)))
  }, [])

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

  function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    void run(async () => {
      const data = Object.fromEntries(new FormData(form))
      const message = await api<Message>('messages', 'POST', data)
      setMessages((all = []) => [message, ...all])
      setOpenId(message.id)
      form.reset()
    })
  }

  const remove = (message: Message) =>
    run(async () => {
      if (!window.confirm(`Delete “${message.title}”?`)) return
      await api(`messages/${message.id}`, 'DELETE')
      props.setEdits(({ [message.id]: _, ...rest }) => rest)
      setMessages((all = []) => all.filter((m) => m.id !== message.id))
    })

  const open = messages?.find((m) => m.id === openId)

  return (
    <>
      <form className="compose" onSubmit={create}>
        <h2>Write a message</h2>
        <label>
          Title, only you see this
          <input name="title" maxLength={200} required />
        </label>
        <label>
          Message
          <textarea name="body" rows={4} maxLength={20000} required />
        </label>
        <button className="primary" disabled={busy}>Create draft</button>
      </form>
      {error && <p className="alert" role="alert">{error}</p>}

      {messages && messages.length > 0 && (
        <ul className="list">
          {messages.map((m) => (
            <li key={m.id}>
              <button aria-pressed={m.id === openId} onClick={() => setOpenId(m.id)}>
                <span>{m.title}</span>
                <span className={`state ${messageState(m).toLowerCase()}`}><span>{messageState(m)}</span></span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {open && (
        <MessageEditor
          key={open.id}
          message={open}
          heading={open.title}
          onChange={(message) =>
            setMessages((all = []) => all.map((m) => (m.id === message.id ? message : m)))
          }
          extraAction={
            !open.locked && (
              <button className="quiet" disabled={busy} onClick={() => remove(open)}>Delete message</button>
            )
          }
          {...props}
        />
      )}
    </>
  )
}
