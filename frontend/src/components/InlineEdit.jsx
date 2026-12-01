import { useEffect, useRef, useState } from 'react'

/** A text field that saves on Enter or when focus leaves, and cancels on Escape.
 * Blank or unchanged text cancels instead of saving. `onDone(byKey)` says whether a
 * key closed it (Enter or Escape), so the caller can put focus back where editing
 * began; when focus simply moved elsewhere, it is left there. */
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
