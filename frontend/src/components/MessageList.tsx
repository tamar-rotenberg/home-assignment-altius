import { useEffect, useRef } from 'react'
import type { Message } from '../types'

interface MessageListProps {
  messages: Message[]
}

export function MessageList({ messages }: MessageListProps) {
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  if (messages.length === 0) {
    return (
      <div className="message-list message-list--empty">
        <p className="message-list__hint">
          Ask a question about the investor documents to get started.
        </p>
      </div>
    )
  }

  return (
    <div className="message-list">
      {messages.map((message) => (
        <div
          key={message.id}
          className={`message message--${message.role}`}
        >
          <div className="message__bubble">
            {message.content}
            {message.citations && message.citations.length > 0 && (
              <div className="message__citations">
                Sources:{' '}
                {message.citations
                  .map((citation) => `${citation.filename} (${citation.reporting_period ?? 'period unknown'})`)
                  .join(' · ')}
              </div>
            )}
          </div>
        </div>
      ))}
      <div ref={bottomRef} />
    </div>
  )
}
