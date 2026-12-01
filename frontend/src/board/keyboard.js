import { sortableKeyboardCoordinates } from '@dnd-kit/sortable'

import { isListKey } from './moves.js'

/** Keyboard moves for a lifted card. Up and Down move it within its list (dnd-kit's
 * default). Left and Right jump to the top of the neighbouring list, including an
 * empty one; the default only aims at the nearest card, so it could not reach an
 * empty list and could skip a list entirely. */
export function laneKeyboardCoordinates(event, args) {
  const { collisionRect, droppableRects, droppableContainers } = args.context
  if ((event.code !== 'ArrowLeft' && event.code !== 'ArrowRight') || !collisionRect) {
    return sortableKeyboardCoordinates(event, args)
  }
  event.preventDefault()
  const lanes = droppableContainers
    .getEnabled()
    .filter((container) => isListKey(container.id))
    .map((container) => droppableRects.get(container.id))
    .filter(Boolean)
    .sort((a, b) => a.left - b.left)
  const centre = collisionRect.left + collisionRect.width / 2
  const current = lanes.findIndex((rect) => centre >= rect.left && centre <= rect.right)
  if (current === -1) return undefined
  const target = lanes[current + (event.code === 'ArrowRight' ? 1 : -1)]
  if (!target) return undefined
  return { x: target.left + (target.width - collisionRect.width) / 2, y: target.top + 4 }
}
