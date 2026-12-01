import { useEffect } from 'react'

/** Each page names itself in the browser tab and in screen readers' page title. */
export function usePageTitle(title) {
  useEffect(() => {
    document.title = title ? `${title} – Lanes` : 'Lanes'
  }, [title])
}

/** Focus an element once React has drawn the change that put it on the screen. */
export function focusSoon(find) {
  requestAnimationFrame(() => find()?.focus())
}
