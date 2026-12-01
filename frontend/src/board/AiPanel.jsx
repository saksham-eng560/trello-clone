import { useState } from 'react'

import { api } from '../api.js'

/** Ask the AI to summarize the board, or ask it a question about the board. */
export default function AiPanel({ boardId }) {
  const [question, setQuestion] = useState('')
  const [reply, setReply] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function ask(text) {
    setBusy(true)
    setError('')
    setReply('')
    try {
      const result = await api.askAi(boardId, text)
      setReply(result.reply)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="ai-panel" aria-label="AI assistant">
      <div className="ai-controls">
        <button
          type="button"
          className="button button-primary"
          disabled={busy}
          onClick={() => ask(null)}
        >
          Summarize board
        </button>
        <form
          className="ai-ask"
          onSubmit={(e) => {
            e.preventDefault()
            if (question.trim()) ask(question.trim())
          }}
        >
          <input
            aria-label="Ask about this board"
            placeholder="Ask about this board, e.g. what's left to do?"
            maxLength={500}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
          />
          <button type="submit" className="button button-quiet-dark" disabled={busy || !question.trim()}>
            Ask
          </button>
        </form>
      </div>
      <div className="ai-result" role="status">
        {busy && <p>Thinking…</p>}
        {reply && (
          <div className="ai-reply">
            <p>{reply}</p>
            <button type="button" className="link-button" onClick={() => setReply('')}>
              Close
            </button>
          </div>
        )}
      </div>
      {error && (
        <p className="banner" role="alert">
          {error}
        </p>
      )}
    </section>
  )
}
