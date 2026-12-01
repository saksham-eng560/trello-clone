import { useSortable } from '@dnd-kit/sortable'
import { CSS } from '@dnd-kit/utilities'
import { useRef, useState } from 'react'

import Icon from '../components/Icon.jsx'
import InlineEdit from '../components/InlineEdit.jsx'
import Menu from '../components/Menu.jsx'
import { focusSoon } from '../components/utils.js'
import { cardKey } from './moves.js'

/** The card as it looks while being dragged. */
export function CardPreview({ card }) {
  return (
    <div className="card is-lifted">
      <span className="card-title">{card.title}</span>
    </div>
  )
}

/** `place` = where the card is: {index, count, listIndex, otherLists}. */
export default function CardItem({ card, place, actions, dragDisabled }) {
  const [editing, setEditing] = useState(false)
  const handle = useRef(null)
  const {
    attributes,
    listeners,
    setNodeRef,
    setActivatorNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({ id: cardKey(card.id), disabled: editing || dragDisabled })

  const style = { transform: CSS.Translate.toString(transform), transition }
  const { index, count, listIndex, otherLists } = place

  // Every move is also in this menu, so you never have to drag.
  const menuItems = [
    {
      label: 'Move up',
      disabled: index === 0,
      onSelect: () => actions.moveCardTo(card, listIndex, index - 1),
    },
    {
      label: 'Move down',
      disabled: index === count - 1,
      onSelect: () => actions.moveCardTo(card, listIndex, index + 1),
    },
    ...otherLists.map((list) => ({
      label: `Move to ${list.name}`,
      onSelect: () => actions.moveCardTo(card, list.index, Infinity),
    })),
    { label: 'Delete card', danger: true, onSelect: () => actions.deleteCard(card) },
  ]

  return (
    <li
      ref={setNodeRef}
      style={style}
      data-card-id={card.id}
      className={isDragging ? 'card is-placeholder' : 'card'}
    >
      {editing ? (
        <InlineEdit
          value={card.title}
          label="Card title"
          maxLength={500}
          className="card-edit"
          onSave={(title) => actions.renameCard(card, title)}
          onDone={(byKey) => {
            setEditing(false)
            if (byKey) focusSoon(() => handle.current)
          }}
        />
      ) : (
        <>
          {/* Drag the card, or focus it and press Space. A click edits the title. */}
          <div
            ref={(node) => {
              setActivatorNodeRef(node)
              handle.current = node
            }}
            className="card-title"
            {...attributes}
            {...listeners}
            aria-roledescription="draggable card"
            onClick={() => setEditing(true)}
          >
            {card.title}
          </div>
          <div className="card-actions">
            <button
              type="button"
              className="icon-button"
              aria-label={`Edit card: ${card.title}`}
              onClick={() => setEditing(true)}
            >
              <Icon name="edit" />
            </button>
            <Menu label={`More actions for card: ${card.title}`} items={menuItems} />
          </div>
        </>
      )}
    </li>
  )
}
