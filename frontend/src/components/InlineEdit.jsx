import { useEffect, useRef, useState } from 'react'

/** A text box for renaming: Enter or clicking away saves, Escape cancels.
 * onDone(byKey) tells the caller whether a key closed it, to put focus back. */
export default function InlineEdit({ value, label, maxLength, onSave, onDone, className = '' }) {
  const [text, setText] = useState(value)
  const input = useRef(null)
  const finished = useRef(false)

  useEffect(() => {
    input.current?.focus()
    input.current?.select()
  }, [])

  function finish(save, byKey) {
    if (finished.current) return
    finished.current = true
    const trimmed = text.trim()
    if (save && trimmed && trimmed !== value) onSave(trimmed)
    onDone(byKey)
  }

  return (
    <input
      ref={input}
      className={`inline-edit ${className}`}
      aria-label={label}
      value={text}
      maxLength={maxLength}
      onChange={(e) => setText(e.target.value)}
      onBlur={() => finish(true, false)}
      onKeyDown={(e) => {
        if (e.key === 'Enter') {
          e.preventDefault()
          finish(true, true)
        } else if (e.key === 'Escape') {
          e.preventDefault()
          finish(false, true)
        }
      }}
    />
  )
}
