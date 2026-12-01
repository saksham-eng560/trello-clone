import {
  closestCorners,
  DndContext,
  DragOverlay,
  KeyboardSensor,
  MeasuringStrategy,
  MouseSensor,
  TouchSensor,
  useSensor,
  useSensors,
} from '@dnd-kit/core'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router'

import { api } from '../api.js'
import { CardPreview } from '../board/CardItem.jsx'
import { laneKeyboardCoordinates } from '../board/keyboard.js'
import Lane from '../board/Lane.jsx'
import {
  cardKey,
  idFromKey,
  isListKey,
  listIndexOf,
  locate,
  moveCard,
  moveList,
  moveRequest,
} from '../board/moves.js'
import AddForm from '../components/AddForm.jsx'
import InlineEdit from '../components/InlineEdit.jsx'
import { focusSoon, usePageTitle } from '../components/page.js'

const SCREEN_READER_INSTRUCTIONS = {
  draggable:
    'To move a card, press Space or Enter. Use the arrow keys to move it within its ' +
    'list or to another list, then press Space or Enter to drop it, or Escape to cancel. ' +
    "The card's actions menu can also move it.",
}

export default function BoardPage() {
  const { boardId } = useParams()
  const [board, setBoard] = useState(null) // {id, name}
  const [lists, setLists] = useState([])
  const [status, setStatus] = useState('loading') // loading | ready | missing | failed
  const [notice, setNotice] = useState(null) // {text, n}: n changes so a repeat is re-read
  const [said, setSaid] = useState('') // polite announcement after an action
  const [outOfSync, setOutOfSync] = useState(false)
  const [renaming, setRenaming] = useState(false)
  const [activeCard, setActiveCard] = useState(null)
  const nameButton = useRef(null)

  usePageTitle(board?.name ?? 'Board')

  // ----- keeping the screen in step with the server --------------------------------
  //
  // Moves are shown at once and saved in the background, one request at a time
  // (`pending`), so they reach the server in the order they were made. If one fails,
  // the board is reloaded once nothing is left in the queue; reloading earlier would
  // show the server's state without the moves still waiting to be sent.
  //
  // `version` goes up on every change to the lists. A failed move is put back on the
  // screen at once only if nothing has changed since it was made; otherwise the
  // reload sorts it out, because restoring an old copy would undo later changes.

  const version = useRef(0)
  const pending = useRef(Promise.resolve())
  const inFlight = useRef(0)
  const needsReload = useRef(false)
  const loadSeq = useRef(0)
  const dragStart = useRef(null) // {lists, version} when the current drag began

  const showError = useCallback((text) => setNotice((n) => ({ text, n: (n?.n ?? 0) + 1 })), [])

  const change = useCallback((update) => {
    version.current += 1
    setLists(update)
  }, [])

  const load = useCallback(async () => {
    const seq = ++loadSeq.current
    try {
      const data = await api.board(boardId)
      if (seq !== loadSeq.current) return // a newer reload has started; its answer wins
      setBoard({ id: data.id, name: data.name })
      change(data.lists)
      setStatus('ready')
      setOutOfSync(false)
    } catch (err) {
      if (seq !== loadSeq.current) return
      if (err.status === 404 || err.status === 422) {
        setStatus('missing')
      } else {
        showError(err.message)
        setStatus((s) => (s === 'loading' ? 'failed' : s))
        setOutOfSync(true)
      }
    }
  }, [boardId, change, showError])

  useEffect(() => {
    load()
  }, [load])

  const reloadIfSettled = useCallback(() => {
    if (needsReload.current && inFlight.current === 0 && !dragStart.current) {
      needsReload.current = false
      load()
    }
  }, [load])

  /** Save a change that is already on the screen. `before` is the lists as they were
   * just before it, put back if the save fails and nothing else changed meanwhile. */
  const save = useCallback(
    (request, before, failure) => {
      const madeAt = version.current
      inFlight.current += 1
      pending.current = pending.current
        .then(request)
        .then(
          () => null,
          (err) => {
            if (version.current === madeAt && !dragStart.current) change(before)
            showError(`${failure} ${err.message}`)
            needsReload.current = true
          },
        )
        .finally(() => {
          inFlight.current -= 1
          reloadIfSettled()
        })
    },
    [change, reloadIfSettled, showError],
  )

  /** A request that is not shown in advance failed: say why and resync. */
  const fail = useCallback(
    (err) => {
      showError(err.message)
      needsReload.current = true
      reloadIfSettled()
    },
    [reloadIfSettled, showError],
  )

  // ----- drag and drop -------------------------------------------------------------

  const sensors = useSensors(
    useSensor(MouseSensor, { activationConstraint: { distance: 5 } }),
    // On touch screens a short press starts a drag, so a swipe still scrolls the board.
    useSensor(TouchSensor, { activationConstraint: { delay: 200, tolerance: 6 } }),
    // When the target list is off to the side, the sensor scrolls the board under the
    // card rather than moving the card. A smooth scroll is still running when it
    // checks what the card is over, so the card landed short; scroll at once instead.
    useSensor(KeyboardSensor, {
      coordinateGetter: laneKeyboardCoordinates,
      scrollBehavior: 'instant',
    }),
  )
  const noSensors = useSensors()

  function handleDragStart({ active }) {
    dragStart.current = { lists, version: version.current }
    const at = locate(lists, idFromKey(active.id))
    setActiveCard(at && lists.find((l) => l.id === at.listId).cards[at.index])
  }

  /** While dragging over another list, move the card into it so the lists make room. */
  function handleDragOver({ active, over }) {
    if (!over) return
    setLists((current) => {
      const from = listIndexOf(current, active.id)
      const to = listIndexOf(current, over.id)
      if (from === -1 || to === -1 || from === to) return current
      const target = current[to].cards
      let index = target.length // over the list itself: append
      if (!isListKey(over.id)) {
        const overIndex = target.findIndex((c) => cardKey(c.id) === over.id)
        const translated = active.rect.current.translated
        const below = translated && translated.top > over.rect.top + over.rect.height
        index = overIndex + (below ? 1 : 0)
      }
      return moveCard(current, idFromKey(active.id), to, index)
    })
  }

  /** Undo the live preview of a drag that did not complete, unless the board was
   * reloaded during the drag (then the reloaded state stands). */
  function abandonDrag(start) {
    if (start && version.current === start.version) setLists(start.lists)
  }

  function handleDragEnd({ active, over }) {
    const start = dragStart.current
    dragStart.current = null
    setActiveCard(null)
    if (!start) return
    if (!over || version.current !== start.version) {
      abandonDrag(start)
      reloadIfSettled()
      return
    }
    const cardId = idFromKey(active.id)
    let after = lists
    // Reordering inside one list happens here; moves between lists already happened
    // in handleDragOver.
    const listIndex = listIndexOf(lists, active.id)
    if (listIndex !== -1 && listIndex === listIndexOf(lists, over.id) && !isListKey(over.id)) {
      const to = lists[listIndex].cards.findIndex((c) => cardKey(c.id) === over.id)
      after = moveCard(lists, cardId, listIndex, to)
    }
    const body = moveRequest(start.lists, after, cardId)
    if (!body) {
      setLists(after)
      reloadIfSettled()
      return
    }
    change(after)
    const title = activeCard?.title ?? 'the card'
    save(
      () => api.updateCard(cardId, body),
      start.lists,
      `Couldn't move "${title}", so it was put back.`,
    )
    reloadIfSettled()
  }

  function handleDragCancel() {
    abandonDrag(dragStart.current)
    dragStart.current = null
    setActiveCard(null)
    reloadIfSettled()
  }

  // Screen-reader announcements. dnd-kit calls these before this render's state
  // updates land, so the landing place is worked out from `over` (where a card over
  // another card ends up: at that card's index), not from the card's current place.
  const titleOf = (key) => {
    const at = locate(lists, idFromKey(key))
    return at ? lists.find((l) => l.id === at.listId).cards[at.index].title : 'card'
  }
  const landing = (active, over) => {
    const list = lists[listIndexOf(lists, over.id)]
    if (!list) return 'nowhere'
    const sameList = listIndexOf(lists, active.id) === listIndexOf(lists, over.id)
    const size = list.cards.length + (sameList ? 0 : 1)
    const index = isListKey(over.id)
      ? sameList
        ? locate(lists, idFromKey(active.id)).index
        : list.cards.length
      : list.cards.findIndex((c) => cardKey(c.id) === over.id)
    return `${list.name}, position ${index + 1} of ${size}`
  }
  const announcements = {
    onDragStart: ({ active }) =>
      `Picked up ${titleOf(active.id)}. ${landing(active, { id: active.id })}.`,
    onDragOver: ({ active, over }) =>
      over ? `${titleOf(active.id)} is over ${landing(active, over)}.` : undefined,
    onDragEnd: ({ active, over }) =>
      over
        ? `Dropped ${titleOf(active.id)} in ${landing(active, over)}.`
        : `${titleOf(active.id)} was put back.`,
    onDragCancel: ({ active }) => `Move cancelled. ${titleOf(active.id)} was put back.`,
  }

  // ----- list and card actions -----------------------------------------------------

  const actions = {
    async addCard(list, title) {
      try {
        const card = await api.createCard(list.id, title)
        change((ls) => ls.map((l) => (l.id === list.id ? { ...l, cards: [...l.cards, card] } : l)))
        setSaid(`Added "${card.title}" to ${list.name}.`)
        return true
      } catch (err) {
        fail(err)
        return false
      }
    },
    async renameCard(card, title) {
      try {
        const saved = await api.updateCard(card.id, { title })
        change((ls) =>
          ls.map((l) => ({
            ...l,
            cards: l.cards.map((c) => (c.id === saved.id ? { ...c, title: saved.title } : c)),
          })),
        )
        setSaid(`Renamed the card to "${saved.title}".`)
      } catch (err) {
        fail(err)
      }
    },
    /** The non-drag way to move a card: the card's menu (Move up/down, Move to …). */
    moveCardTo(card, toListIndex, toIndex) {
      const before = lists
      const after = moveCard(before, card.id, toListIndex, toIndex)
      const body = moveRequest(before, after, card.id)
      if (!body) return
      change(after)
      save(
        () => api.updateCard(card.id, body),
        before,
        `Couldn't move "${card.title}", so it was put back.`,
      )
      const list = after[toListIndex]
      setSaid(`Moved "${card.title}" to ${list.name}, position ${body.position + 1} of ${list.cards.length}.`)
      focusSoon(() => document.querySelector(`[data-card-id="${card.id}"] .card-title`))
    },
    async deleteCard(card) {
      const at = locate(lists, card.id)
      try {
        await api.deleteCard(card.id)
        change((ls) => ls.map((l) => ({ ...l, cards: l.cards.filter((c) => c.id !== card.id) })))
        setSaid(`Deleted "${card.title}".`)
        // Focus the card that took its place, or the one above, or "Add a card".
        focusSoon(() => {
          const lane = document.getElementById(`lane-${at?.listId}`)
          const titles = lane?.querySelectorAll('.card-title') ?? []
          return titles[Math.min(at?.index ?? 0, titles.length - 1)] ?? lane?.querySelector('.add-trigger')
        })
      } catch (err) {
        fail(err)
      }
    },
    async renameList(list, name) {
      try {
        const saved = await api.updateList(list.id, { name })
        change((ls) => ls.map((l) => (l.id === saved.id ? { ...l, name: saved.name } : l)))
        setSaid(`Renamed the list to "${saved.name}".`)
      } catch (err) {
        fail(err)
      }
    },
    moveList(list, toIndex) {
      const before = lists
      change(moveList(before, list.id, toIndex))
      save(
        () => api.updateList(list.id, { position: toIndex }),
        before,
        `Couldn't move the list "${list.name}", so it was put back.`,
      )
      setSaid(`Moved the list "${list.name}" to position ${toIndex + 1} of ${lists.length}.`)
    },
    async deleteList(list) {
      const cards = list.cards.length
      const what = cards ? ` and its ${cards} ${cards === 1 ? 'card' : 'cards'}` : ''
      if (!window.confirm(`Delete the list "${list.name}"${what}?`)) return
      const index = lists.findIndex((l) => l.id === list.id)
      try {
        await api.deleteList(list.id)
        change((ls) => ls.filter((l) => l.id !== list.id))
        setSaid(`Deleted the list "${list.name}".`)
        // Focus the list that took its place, or "Add a list".
        focusSoon(
          () =>
            document.querySelectorAll('.lane-title button')[index] ??
            document.querySelector('.lane-new .add-trigger'),
        )
      } catch (err) {
        fail(err)
      }
    },
  }

  async function addList(name) {
    try {
      const list = await api.createList(board.id, name)
      change((ls) => [...ls, { ...list, cards: [] }])
      setSaid(`Added the list "${list.name}".`)
      return true
    } catch (err) {
      fail(err)
      return false
    }
  }

  async function renameBoard(name) {
    try {
      const saved = await api.renameBoard(board.id, name)
      setBoard((b) => ({ ...b, name: saved.name }))
      setSaid(`Renamed the board to "${saved.name}".`)
    } catch (err) {
      fail(err)
    }
  }

  // ----- render ----------------------------------------------------------------------

  if (status === 'loading') return <p className="page-status">Loading board…</p>
  if (status === 'missing' || status === 'failed') {
    return (
      <main className="page narrow">
        <h1 className="page-title">
          {status === 'missing' ? 'Board not found' : 'Could not load this board'}
        </h1>
        <p>
          {status === 'missing'
            ? "It may have been deleted, or it isn't one of your boards."
            : notice?.text}{' '}
          <Link to="/">Go to your boards</Link>.
        </p>
      </main>
    )
  }

  return (
    <main className="board-page">
      <div className="board-bar">
        <Link to="/" className="board-back">
          All boards
        </Link>
        {renaming ? (
          <InlineEdit
            value={board.name}
            label="Board name"
            maxLength={200}
            className="board-name-edit"
            onSave={renameBoard}
            onDone={(byKey) => {
              setRenaming(false)
              if (byKey) focusSoon(() => nameButton.current)
            }}
          />
        ) : (
          <h1 className="board-name">
            <button
              ref={nameButton}
              type="button"
              onClick={() => setRenaming(true)}
              title="Rename board"
            >
              {board.name}
            </button>
          </h1>
        )}
      </div>

      <p className="visually-hidden" role="status">
        {said}
      </p>

      {notice && (
        <p key={notice.n} className="banner board-banner" role="alert">
          {outOfSync ? `${notice.text} The board may be out of date. ` : `${notice.text} `}
          {outOfSync ? (
            <button type="button" className="link-button" onClick={load}>
              Reload board
            </button>
          ) : (
            <button type="button" className="link-button" onClick={() => setNotice(null)}>
              Dismiss
            </button>
          )}
        </p>
      )}

      <DndContext
        sensors={outOfSync ? noSensors : sensors}
        collisionDetection={closestCorners}
        measuring={{ droppable: { strategy: MeasuringStrategy.Always } }}
        accessibility={{ announcements, screenReaderInstructions: SCREEN_READER_INSTRUCTIONS }}
        onDragStart={handleDragStart}
        onDragOver={handleDragOver}
        onDragEnd={handleDragEnd}
        onDragCancel={handleDragCancel}
      >
        <div className="lanes">
          {lists.map((list, index) => (
            <Lane
              key={list.id}
              list={list}
              index={index}
              lists={lists}
              actions={actions}
              dragDisabled={outOfSync}
            />
          ))}
          <div className="lane lane-new">
            <AddForm
              triggerLabel={lists.length ? 'Add another list' : 'Add a list'}
              fieldLabel="List name"
              submitLabel="Add list"
              maxLength={200}
              onAdd={addList}
            />
          </div>
        </div>
        <DragOverlay>{activeCard ? <CardPreview card={activeCard} /> : null}</DragOverlay>
      </DndContext>
    </main>
  )
}
