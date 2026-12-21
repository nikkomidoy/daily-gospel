export type Channel = 'whatsapp' | 'facebook'

export interface Destination {
  id: number
  name: string
  channel: Channel
  kind: 'group' | 'personal'
  mode: 'share' | 'api'
  address: string
}

export interface Delivery {
  id: number
  destination: Destination
  status: 'pending' | 'sending' | 'sent' | 'failed'
  error: string
  sent_at: string | null
  share_url: string | null
  in_progress: boolean
}

export interface Message {
  id: number
  kind: 'gospel' | 'custom'
  date: string | null
  title: string
  reference: string
  body: string
  status: 'draft' | 'approved'
  approved_by: string | null
  approved_at: string | null
  locked: boolean
  deliveries: Delivery[]
}

export interface Day {
  date: string
  message: Message | null
  error: string | null
}

export interface Session {
  username: string | null
  api_configured: Record<Channel, boolean>
}

export const channelName: Record<Channel, string> = {
  whatsapp: 'WhatsApp',
  facebook: 'Messenger',
}

/** Django errors are {detail} or {field: [text]}; show whichever text is there. */
function errorText(data: unknown): string {
  if (typeof data === 'string') return data
  if (Array.isArray(data)) return errorText(data[0])
  if (data && typeof data === 'object') return errorText(Object.values(data)[0])
  return ''
}

export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const csrf = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)?.[1] ?? ''
  let response: Response
  try {
    response = await fetch(`/api/${path}`, {
      method,
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new Error('The server could not be reached. Check your connection and try again.')
  }
  if (response.status === 204) return undefined as T
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(errorText(data) || `Something went wrong (error ${response.status}).`)
  }
  return data
}

export const errorMessage = (error: unknown) =>
  error instanceof Error ? error.message : String(error)
