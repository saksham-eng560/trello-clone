import { describe, expect, it } from 'vitest'

import { errorMessage } from '../api.js'
import {
  cardKey,
  idFromKey,
  listIndexOf,
  listKey,
  locate,
  moveCard,
  moveList,
  moveRequest,
} from './moves.js'

const board = () => [
  { id: 1, name: 'Todo', cards: [{ id: 10 }, { id: 11 }, { id: 12 }] },
  { id: 2, name: 'Done', cards: [{ id: 20 }] },
  { id: 3, name: 'Empty', cards: [] },
]
const ids = (lists) => lists.map((l) => l.cards.map((c) => c.id))

describe('keys', () => {
  it('keeps list and card ids apart', () => {
    expect(cardKey(1)).not.toBe(listKey(1))
    expect(idFromKey(cardKey(42))).toBe(42)
  })

  it('finds the list a key belongs to', () => {
    expect(listIndexOf(board(), listKey(2))).toBe(1)
    expect(listIndexOf(board(), cardKey(12))).toBe(0)
    expect(listIndexOf(board(), cardKey(99))).toBe(-1)
  })
})

describe('moveCard', () => {
  it('reorders within a list', () => {
    expect(ids(moveCard(board(), 10, 0, 2))).toEqual([[11, 12, 10], [20], []])
  })

  it('moves to another list and records the new list id', () => {
    const after = moveCard(board(), 11, 1, 0)
    expect(ids(after)).toEqual([[10, 12], [11, 20], []])
    expect(after[1].cards[0].list_id).toBe(2)
  })

  it('drops into an empty list and clamps a past-the-end index', () => {
    expect(ids(moveCard(board(), 20, 2, 99))).toEqual([[10, 11, 12], [], [20]])
  })

  it('does not mutate its input', () => {
    const before = board()
    moveCard(before, 10, 1, 0)
    expect(ids(before)).toEqual([[10, 11, 12], [20], []])
  })

  it('ignores an unknown card', () => {
    const before = board()
    expect(moveCard(before, 99, 0, 0)).toBe(before)
  })
})

describe('moveRequest', () => {
  it('sends the final list and index', () => {
    const before = board()
    expect(moveRequest(before, moveCard(before, 12, 1, 1), 12)).toEqual({
      list_id: 2,
      position: 1,
    })
  })

  it('sends nothing when the card ends where it started', () => {
    const before = board()
    expect(moveRequest(before, before, 11)).toBeNull()
    const outAndBack = moveCard(moveCard(before, 11, 1, 0), 11, 0, 1)
    expect(moveRequest(before, outAndBack, 11)).toBeNull()
  })
})

describe('moveList', () => {
  it('moves a list and clamps the index', () => {
    expect(moveList(board(), 1, 2).map((l) => l.id)).toEqual([2, 3, 1])
    expect(moveList(board(), 3, -5).map((l) => l.id)).toEqual([3, 1, 2])
  })
})

describe('locate', () => {
  it('finds a card', () => {
    expect(locate(board(), 20)).toEqual({ listId: 2, index: 0 })
    expect(locate(board(), 99)).toBeNull()
  })
})

describe('errorMessage', () => {
  it('reads both error shapes the server sends', () => {
    expect(errorMessage(404, { detail: 'Card 7 not found' })).toBe('Card 7 not found')
    expect(
      errorMessage(422, { detail: [{ msg: 'too short' }, { msg: 'not an email' }] }),
    ).toBe('too short; not an email')
  })

  it('explains a server failure instead of echoing the status line', () => {
    expect(errorMessage(500, null, 'Internal Server Error')).toBe(
      'The server had a problem. Try again in a moment.',
    )
  })

  it('falls back to the status text for other non-JSON errors', () => {
    expect(errorMessage(413, null, 'Payload Too Large')).toBe('Payload Too Large')
    expect(errorMessage(418, null, '')).toBe('Request failed (418)')
  })
})
