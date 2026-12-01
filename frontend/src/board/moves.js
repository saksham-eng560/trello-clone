// Helpers for moving cards and lists. The board state is the server's shape:
// lists in order, each with its cards in order. Nothing here changes its input.

import { sortableKeyboardCoordinates } from '@dnd-kit/sortable'

// dnd-kit needs ids that are unique across lists and cards, so prefix them.
export const cardKey = (id) => `card-${id}`
export const listKey = (id) => `list-${id}`
export const isListKey = (key) => String(key).startsWith('list-')
export const idFromKey = (key) => Number(String(key).split('-')[1])

/** Index of the list that is `key`, or that holds the card `key`. -1 if none. */
export function listIndexOf(lists, key) {
  if (isListKey(key)) return lists.findIndex((l) => listKey(l.id) === key)
  return lists.findIndex((l) => l.cards.some((c) => cardKey(c.id) === key))
}

/** Where a card is: {listId, index}, or null. */
export function locate(lists, cardId) {
  for (const list of lists) {
    const index = list.cards.findIndex((c) => c.id === cardId)
    if (index !== -1) return { listId: list.id, index }
  }
  return null
}

/** Move a card to position `toIndex` of the list at `toListIndex`. */
export function moveCard(lists, cardId, toListIndex, toIndex) {
  const from = locate(lists, cardId)
  if (!from || !lists[toListIndex]) return lists
  const card = lists.find((l) => l.id === from.listId).cards[from.index]
  const without = lists.map((l) =>
    l.id === from.listId ? { ...l, cards: l.cards.filter((c) => c.id !== cardId) } : l,
  )
  const target = without[toListIndex]
  const index = Math.max(0, Math.min(toIndex, target.cards.length))
  const cards = [...target.cards]
  cards.splice(index, 0, { ...card, list_id: target.id })
  return without.map((l, i) => (i === toListIndex ? { ...l, cards } : l))
}

/** Move a list to position `toIndex`. */
export function moveList(lists, listId, toIndex) {
  const from = lists.findIndex((l) => l.id === listId)
  if (from === -1) return lists
  const rest = lists.filter((l) => l.id !== listId)
  const index = Math.max(0, Math.min(toIndex, rest.length))
  return [...rest.slice(0, index), lists[from], ...rest.slice(index)]
}

/** The PATCH body for a card that moved, or null if it ended where it started. */
export function moveRequest(before, after, cardId) {
  const was = locate(before, cardId)
  const now = locate(after, cardId)
  if (!was || !now || (was.listId === now.listId && was.index === now.index)) return null
  return { list_id: now.listId, position: now.index }
}

/** Arrow keys while a card is lifted: up/down within the list (dnd-kit's default),
 * left/right jump to the next list, even an empty one. */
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
