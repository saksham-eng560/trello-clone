import { useEffect, useRef, useState } from 'react'

import Icon from './Icon.jsx'

/** "Add a card" / "Add a list": a button that opens a one-field form. The form
 * stays open after adding, so several items can be typed in a row. Closing it with
 * Escape or Cancel puts focus back on the button. */
export default function AddForm({ triggerLabel, fieldLabel, submitLabel, maxLength, onAdd }) {
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const input = useRef(null)
  const trigger = useRef(null)
  const refocus = useRef(false)

  useEffect(() => {
    if (!open && refocus.current) {
      refocus.current = false
      trigger.current?.focus()
    }
  }, [open])

  function close() {
    refocus.current = true
    setOpen(false)
  }

  if (!open) {
    return (
      <button ref={trigger} type="button" className="add-trigger" onClick={() => setOpen(true)}>
        <Icon name="plus" /> {triggerLabel}
      </button>
    )
  }

  async function submit(event) {
    event.preventDefault()
    const trimmed = text.trim()
    if (!trimmed || busy) return
    setBusy(true)
    const added = await onAdd(trimmed)
    setBusy(false)
    if (added) setText('')
    input.current?.focus()
  }

  return (
    <form
      className="add-form"
      onSubmit={submit}
      onKeyDown={(e) => {
        if (e.key === 'Escape') close()
      }}
    >
      <input
        ref={input}
        autoFocus
        aria-label={fieldLabel}
        placeholder={fieldLabel}
        maxLength={maxLength}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <div className="add-form-actions">
        <button type="submit" className="button button-primary" disabled={!text.trim() || busy}>
          {submitLabel}
        </button>
        <button type="button" className="button button-quiet" onClick={close}>
          Cancel
        </button>
      </div>
    </form>
  )
}
