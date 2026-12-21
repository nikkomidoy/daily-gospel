import { useEffect, useState } from 'react'
import { api, errorMessage, type Day, type Message } from './api'
import MessageEditor, { messageState, type EditingProps } from './MessageEditor'

const parse = (iso: string) => new Date(`${iso}T00:00:00`)
const format = (iso: string, options: Intl.DateTimeFormatOptions) =>
  parse(iso).toLocaleDateString(undefined, options)

function toIso(date: Date) {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

function addDays(iso: string, days: number) {
  const date = parse(iso)
  date.setDate(date.getDate() + days)
  return toIso(date)
}

export default function Week(props: EditingProps) {
  const today = toIso(new Date())
  const [selected, setSelected] = useState(today)
  const monday = addDays(selected, -((parse(selected).getDay() + 6) % 7))
  // Tagged with its Monday so a slow answer for another week is never shown.
  const [week, setWeek] = useState<{ monday: string; days: Day[] }>()
  const [error, setError] = useState('')
  const [preparing, setPreparing] = useState(false)

  useEffect(() => {
    let current = true
    setError('')
    api<{ days: Day[] }>(`week?start=${monday}`).then(
      ({ days }) => current && setWeek({ monday, days }),
      (e) => current && setError(errorMessage(e)),
    )
    return () => {
      current = false
    }
  }, [monday])

  async function prepare() {
    setPreparing(true)
    setError('')
    try {
      const { days } = await api<{ days: Day[] }>('week', 'POST', { start: monday })
      setWeek((shown) => (shown && shown.monday !== monday ? shown : { monday, days }))
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setPreparing(false)
    }
  }

  function update(message: Message) {
    setWeek(
      (shown) =>
        shown && {
          ...shown,
          days: shown.days.map((d) => (d.date === message.date ? { ...d, message } : d)),
        },
    )
  }

  const days = week?.monday === monday ? week.days : undefined
  const day = days?.find((d) => d.date === selected)
  const missing = days?.filter((d) => !d.message).length ?? 0
  const short: Intl.DateTimeFormatOptions = { month: 'short', day: 'numeric' }

  return (
    <>
      <div className="weekbar">
        <button onClick={() => setSelected(addDays(selected, -7))} aria-label="Previous week">←</button>
        <h2>
          {format(monday, short)} to {format(addDays(monday, 6), short)}
        </h2>
        <button onClick={() => setSelected(addDays(selected, 7))} aria-label="Next week">→</button>
        {monday > today || addDays(monday, 6) < today ? (
          <button className="quiet" onClick={() => setSelected(today)}>Today</button>
        ) : null}
        {missing > 0 && (
          <button className="primary push" onClick={prepare} disabled={preparing}>
            {preparing ? 'Fetching gospels…' : missing === 7 ? 'Prepare this week' : `Fetch ${missing} missing`}
          </button>
        )}
      </div>
      {error && <p className="alert" role="alert">{error}</p>}

      <ol className="days">
        {Array.from({ length: 7 }, (_, n) => addDays(monday, n)).map((date) => {
          const message = days?.find((d) => d.date === date)?.message
          const state = message ? messageState(message) : 'Not prepared'
          return (
            <li key={date}>
              <button
                aria-pressed={date === selected}
                className={date === today ? 'today' : undefined}
                onClick={() => setSelected(date)}
              >
                <span className="weekday">{format(date, { weekday: 'short' })}</span>
                <span className="number">{format(date, { day: 'numeric' })}</span>
                <span className="reference">{message?.reference}</span>
                {days && <span className={`state ${state.toLowerCase().replaceAll(' ', '-')}`}><span>{state}</span></span>}
              </button>
            </li>
          )
        })}
      </ol>

      {day?.message ? (
        <MessageEditor
          key={day.message.id}
          message={day.message}
          onChange={update}
          heading={format(day.date, { weekday: 'long', month: 'long', day: 'numeric' })}
          {...props}
        />
      ) : day ? (
        <div className="empty">
          <p>{day.error ?? 'No gospel has been fetched for this day yet.'}</p>
        </div>
      ) : (
        !error && <p className="muted">Loading…</p>
      )}
    </>
  )
}
