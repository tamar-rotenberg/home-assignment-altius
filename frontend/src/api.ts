// Typed API helpers. Matches the backend contract exactly:
// POST http://localhost:8000/chat, POST/GET http://localhost:8000/sync(/status)

import type { Citation, SyncStatus } from './types'

export interface ChatHistoryMessage {
  role: 'user' | 'assistant'
  content: string
}

export interface ChatRequest {
  message: string
  history: ChatHistoryMessage[]
}

export interface ChatResponse {
  answer: string
  citations: Citation[]
  grounded: boolean
}

const CHAT_ENDPOINT = 'http://localhost:8000/chat'

export async function sendChatMessage(
  message: string,
  history: ChatHistoryMessage[],
): Promise<ChatResponse> {
  const body: ChatRequest = { message, history }

  const response = await fetch(CHAT_ENDPOINT, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(body),
  })

  if (!response.ok) {
    throw new Error(`Chat request failed with status ${response.status}`)
  }

  return (await response.json()) as ChatResponse
}

const SYNC_ENDPOINT = 'http://localhost:8000/sync'
const SYNC_STATUS_ENDPOINT = 'http://localhost:8000/sync/status'

export class SyncAlreadyRunningError extends Error {}

export async function startSync(): Promise<SyncStatus> {
  const response = await fetch(SYNC_ENDPOINT, { method: 'POST' })

  if (response.status === 409) {
    throw new SyncAlreadyRunningError('A sync is already running')
  }
  if (!response.ok) {
    throw new Error(`Sync request failed with status ${response.status}`)
  }

  return (await response.json()) as SyncStatus
}

export async function getSyncStatus(): Promise<SyncStatus> {
  const response = await fetch(SYNC_STATUS_ENDPOINT)

  if (!response.ok) {
    throw new Error(`Sync status request failed with status ${response.status}`)
  }

  return (await response.json()) as SyncStatus
}
