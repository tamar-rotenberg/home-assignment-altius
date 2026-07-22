import { useState } from 'react'
import { sendChatMessage } from '../api'
import type { ChatHistoryMessage } from '../api'
import type { Message } from '../types'
import { MessageList } from './MessageList'
import { MessageInput } from './MessageInput'

let messageIdCounter = 0
function nextId(): string {
  messageIdCounter += 1
  return `msg-${messageIdCounter}`
}

export function ChatPanel() {
  const [messages, setMessages] = useState<Message[]>([])
  const [isSending, setIsSending] = useState(false)

  const handleSend = async (text: string) => {
    // History excludes the message currently being sent.
    const history: ChatHistoryMessage[] = messages.map((message) => ({
      role: message.role,
      content: message.content,
    }))

    const userMessage: Message = { id: nextId(), role: 'user', content: text }
    setMessages((prev) => [...prev, userMessage])
    setIsSending(true)

    try {
      const response = await sendChatMessage(text, history)
      const assistantMessage: Message = {
        id: nextId(),
        role: 'assistant',
        content: response.answer,
        citations: response.citations,
      }
      setMessages((prev) => [...prev, assistantMessage])
    } catch (error) {
      const errorMessage: Message = {
        id: nextId(),
        role: 'assistant',
        content:
          'Sorry, something went wrong reaching the chat service. Please try again.',
      }
      setMessages((prev) => [...prev, errorMessage])
      console.error('Chat request failed:', error)
    } finally {
      setIsSending(false)
    }
  }

  return (
    <div className="chat-panel">
      <header className="chat-panel__header">
        <h1>Grounded Chat</h1>
        <p>Ask questions about your investor documents</p>
      </header>
      <MessageList messages={messages} />
      <MessageInput disabled={isSending} onSend={handleSend} />
    </div>
  )
}
