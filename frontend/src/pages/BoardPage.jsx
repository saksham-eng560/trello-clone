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
import AiPanel from '../board/AiPanel.jsx'
import { CardPreview } from '../board/CardItem.jsx'
import Lane from '../board/Lane.jsx'
import {
  cardKey,
  idFromKey,
  isListKey,
  laneKeyboardCoordinates,
  listIndexOf,
  locate,
  moveCard,
  moveList,
  moveRequest,
} from '../board/moves.js'
import AddForm from '../components/AddForm.jsx'
import InlineEdit from '../components/InlineEdit.jsx'
import { focusSoon, usePageTitle } from '../components/utils.js'

const SCREEN_READER_INSTRUCTIONS = {
  draggable:
    'To move a card, press Space, use the arrow keys, then press Space again to drop it ' +
    "or Escape to cancel. The card's menu can also move it.",
}

export default function BoardPage() {
  const { boardId } = useParams()
  const [board, setBoard] = useState(null) // {id, name}
  const [lists, setLists] = useState([])
  const [status, setStatus] = useState('loading') // loading | ready | missing | failed
  const [notice, setNotice] = useState(null) // error banner: {text, n}
  const [said, setSaid] = useState('') // message for screen readers
  const [outOfSync, setOutOfSync] = useState(false)
  const [renaming, setRenaming] = useState(false)
  const [activeCard, setActiveCard] = useState(null)
  const nameButton = useRef(null)

  usePageTitle(board?.name ?? 'Board')

  // ----- keeping the screen and the server in step -----------------------------------
  // Moves show on screen at once and are saved in the background, one at a time and in
  // order (the `pending` queue). If a save fails, the board is reloaded from the server
  // once the queue is empty. `version` counts changes, so we only undo a failed move
  // directly when nothing else has changed since.

  const version = useRef(0)
  const pending = useRef(Promise.resolve())
  const inFlight = useRef(0)
  const needsReload = useRef(false)
  const loadCount = useRef(0)
  const dragStart = useRef(null) // {lists, version} while a drag is in progress

  // n changes every time, so the same error twice is still read out.
  const showError = useCallback((text) => setNotice((n) => ({ text, n: (n?.n ?? 0) + 1 })), [])

  const change = useCallback((update) => {
    version.current += 1
    setLists(update)
  }, [])

  const load = useCallback(async () => {
    const thisLoad = ++loadCount.current
    try {
      const data = await api.board(boardId)
      if (thisLoad !== loadCount.current) return // a newer load started; use that one
      setBoard({ id: data.id, name: data.name })
      change(data.lists)
      setStatus('ready')
      setOutOfSync(false)
    } catch (err) {
      if (thisLoad !== loadCount.current) return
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

  /** Save a change that's already on screen. If it fails, put `before` back. */
  const save = useCallback(
    (request, before, failMessage) => {
      const madeAt = version.current
      inFlight.current += 1
      pending.current = pending.current
        .then(request)
        .then(
          () => null,
          (err) => {
            if (version.current === madeAt && !dragStart.current) change(before)
            showError(`${failMessage} ${err.message}`)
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

  /** Any other request failed: show why and reload the board. */
  const fail = useCallback(
    (err) => {
      showError(err.message)
      needsReload.current = true
      reloadIfSettled()
    },
    [reloadIfSettled, showError],
  )

  // ----- drag and drop -----------------------------------------------------------------

  const sensors = useSensors(
    useSensor(MouseSensor, { activationConstraint: { distance: 5 } }),
    // Touch: press and hold, so a normal swipe still scrolls the board.
    useSensor(TouchSensor, { activationConstraint: { delay: 200, tolerance: 6 } }),
    useSensor(KeyboardSensor, {
      coordinateGetter: laneKeyboardCoordinates,
      scrollBehavior: 'instant', // a smooth scroll made keyboard moves land short
    }),
  )
  const noSensors = useSensors()

  function handleDragStart({ active }) {
    dragStart.current = { lists, version: version.current }
    const at = locate(lists, idFromKey(active.id))
    setActiveCard(at && lists.find((l) => l.id === at.listId).cards[at.index])
  }

  /** Dragging over another list: move the card into it so its cards make room. */
  function handleDragOver({ active, over }) {
    if (!over) return
    setLists((current) => {
      const from = listIndexOf(current, active.id)
      const to = listIndexOf(current, over.id)
      if (from === -1 || to === -1 || from === to) return current
      const target = current[to].cards
      let index = target.length // over the empty part of the list: add at the end
      if (!isListKey(over.id)) {
        const overIndex = target.findIndex((c) => cardKey(c.id) === over.id)
        const dragged = active.rect.current.translated
        const below = dragged && dragged.top > over.rect.top + over.rect.height
        index = overIndex + (below ? 1 : 0)
      }
      return moveCard(current, idFromKey(active.id), to, index)
    })
  }

  /** Undo the drag preview, unless the board was reloaded during the drag. */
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
    // A reorder inside one list happens here (moves between lists already happened).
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

  // What screen readers hear during a drag.
  const titleOf = (key) => {
    const at = locate(lists, idFromKey(key))
    return at ? lists.find((l) => l.id === at.listId).cards[at.index].title : 'the card'
  }
  const listName = (key) => lists[listIndexOf(lists, key)]?.name ?? 'no list'
  const announcements = {
    onDragStart: ({ active }) => `Picked up ${titleOf(active.id)}.`,
    onDragOver: ({ active, over }) =>
      over ? `${titleOf(active.id)} is over ${listName(over.id)}.` : undefined,
    onDragEnd: ({ active, over }) =>
      over
        ? `Dropped ${titleOf(active.id)} in ${listName(over.id)}.`
        : `${titleOf(active.id)} was put back.`,
    onDragCancel: ({ active }) => `Move cancelled. ${titleOf(active.id)} was put back.`,
  }

  // ----- card and list actions -------------------------------------------------------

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
    /** Moving from the card's menu (the way to move a card without dragging). */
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
      setSaid(`Moved "${card.title}" to ${after[toListIndex].name}.`)
      focusSoon(() => document.querySelector(`[data-card-id="${card.id}"] .card-title`))
    },
    async deleteCard(card) {
      const at = locate(lists, card.id)
      try {
        await api.deleteCard(card.id)
        change((ls) => ls.map((l) => ({ ...l, cards: l.cards.filter((c) => c.id !== card.id) })))
        setSaid(`Deleted "${card.title}".`)
        // Focus the next card in the list, or "Add a card" if it was the last one.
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
      setSaid(`Moved the list "${list.name}" to position ${toIndex + 1}.`)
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

  // ----- page ------------------------------------------------------------------------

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

      <AiPanel boardId={board.id} />

      <p className="visually-hidden" role="status">
        {said}
      </p>

      {notice && (
        <p key={notice.n} className="banner board-banner" role="alert">
          {notice.text} {outOfSync && 'The board may be out of date. '}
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
