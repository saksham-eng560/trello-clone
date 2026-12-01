import { useEffect } from 'react'

/** Set the browser tab title. */
export function usePageTitle(title) {
  useEffect(() => {
    document.title = title ? `${title} – Lanes` : 'Lanes'
  }, [title])
}

/** Focus an element after React has drawn it. */
export function focusSoon(find) {
  requestAnimationFrame(() => find()?.focus())
}
