import { useEffect, useId, useRef, useState } from 'react'

import Icon from './Icon.jsx'

/** A "⋯" button with a small list of actions. Closes on Escape, an outside click,
 * or scrolling, and returns focus to the button. */
export default function Menu({ label, items }) {
  const [open, setOpen] = useState(false)
  const [place, setPlace] = useState(null)
  const root = useRef(null)
  const trigger = useRef(null)
  const panelId = useId()

  function toggle() {
    if (open) {
      setOpen(false)
      return
    }
    const r = trigger.current.getBoundingClientRect()
    setPlace({ top: r.bottom + 4, right: Math.max(8, window.innerWidth - r.right) })
    setOpen(true)
  }

  useEffect(() => {
    if (!open) return
    const close = () => setOpen(false)
    const onPointer = (e) => !root.current?.contains(e.target) && close()
    const onKey = (e) => {
      if (e.key === 'Escape') {
        close()
        trigger.current?.focus()
      }
    }
    document.addEventListener('pointerdown', onPointer)
    document.addEventListener('keydown', onKey)
    window.addEventListener('resize', close)
    window.addEventListener('scroll', close, true)
    return () => {
      document.removeEventListener('pointerdown', onPointer)
      document.removeEventListener('keydown', onKey)
      window.removeEventListener('resize', close)
      window.removeEventListener('scroll', close, true)
    }
  }, [open])

  return (
    <div
      className="menu"
      ref={root}
      onBlur={(e) => {
        if (open && !root.current?.contains(e.relatedTarget)) setOpen(false)
      }}
    >
      <button
        ref={trigger}
        type="button"
        className="icon-button"
        aria-label={label}
        aria-expanded={open}
        aria-controls={panelId}
        onClick={toggle}
      >
        <Icon name="more" />
      </button>
      {open && (
        <div className="menu-panel" id={panelId} style={place}>
          {items.map((item) => (
            <button
              key={item.label}
              type="button"
              className={item.danger ? 'menu-item danger' : 'menu-item'}
              disabled={item.disabled}
              onClick={() => {
                setOpen(false)
                trigger.current?.focus()
                item.onSelect()
              }}
            >
              {item.label}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
