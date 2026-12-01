// Board state as the server sends it: lists in order, each with its cards in order.
// These helpers never mutate; they return a new array of lists.
//
// dnd-kit needs ids that are unique across lists AND cards, but both are numbered
// from 1 in the database, so they are prefixed.

export const cardKey = (id) => `card-${id}`
export const listKey = (id) => `list-${id}`
export const isListKey = (key) => String(key).startsWith('list-')
export const idFromKey = (key) => Number(String(key).split('-')[1])

/** Index of the list that is `key` (a list key) or contains it (a card key); -1 if none. */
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

/** Move a card to `toIndex` of list number `toListIndex` (clamped to the end). */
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

/** Move list `listId` to position `toIndex` among the lists (clamped). */
export function moveList(lists, listId, toIndex) {
  const from = lists.findIndex((l) => l.id === listId)
  if (from === -1) return lists
  const rest = lists.filter((l) => l.id !== listId)
  const index = Math.max(0, Math.min(toIndex, rest.length))
  return [...rest.slice(0, index), lists[from], ...rest.slice(index)]
}

/** What a drop means for the server: the PATCH body, or null if nothing moved. */
export function moveRequest(before, after, cardId) {
  const was = locate(before, cardId)
  const now = locate(after, cardId)
  if (!was || !now || (was.listId === now.listId && was.index === now.index)) return null
  return { list_id: now.listId, position: now.index }
}
