// Typed API helper for the Grounded Chat Panel.
// Matches the backend contract exactly: POST http://localhost:8000/chat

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
