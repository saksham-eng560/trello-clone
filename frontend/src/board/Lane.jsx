import { useDroppable } from '@dnd-kit/core'
import { SortableContext, verticalListSortingStrategy } from '@dnd-kit/sortable'
import { useRef, useState } from 'react'

import AddForm from '../components/AddForm.jsx'
import InlineEdit from '../components/InlineEdit.jsx'
import Menu from '../components/Menu.jsx'
import { focusSoon } from '../components/page.js'
import CardItem from './CardItem.jsx'
import { cardKey, listKey } from './moves.js'

export default function Lane({ list, index, lists, actions, dragDisabled }) {
  const [renaming, setRenaming] = useState(false)
  const titleButton = useRef(null)
  // The card area is a drop target too, so an empty list can still receive cards.
  const { setNodeRef, isOver } = useDroppable({ id: listKey(list.id) })
  const titleId = `lane-title-${list.id}`
  const count = list.cards.length
  const otherLists = lists
    .map((l, i) => ({ index: i, name: l.name, id: l.id }))
    .filter((l) => l.id !== list.id)

  return (
    <section className="lane" id={`lane-${list.id}`} aria-labelledby={titleId}>
      <header className="lane-header">
        {renaming ? (
          <InlineEdit
            value={list.name}
            label="List name"
            maxLength={200}
            className="lane-edit"
            onSave={(name) => actions.renameList(list, name)}
            onDone={(byKey) => {
              setRenaming(false)
              if (byKey) focusSoon(() => titleButton.current)
            }}
          />
        ) : (
          <h2 className="lane-title" id={titleId}>
            <button
              ref={titleButton}
              type="button"
              onClick={() => setRenaming(true)}
              title="Rename list"
            >
              {list.name}
            </button>
          </h2>
        )}
        <span className="lane-count">
          {count}
          <span className="visually-hidden"> {count === 1 ? 'card' : 'cards'}</span>
        </span>
        <Menu
          label={`Actions for list ${list.name}`}
          items={[
            { label: 'Rename list', onSelect: () => setRenaming(true) },
            {
              label: 'Move left',
              disabled: index === 0,
              onSelect: () => actions.moveList(list, index - 1),
            },
            {
              label: 'Move right',
              disabled: index === lists.length - 1,
              onSelect: () => actions.moveList(list, index + 1),
            },
            { label: 'Delete list', danger: true, onSelect: () => actions.deleteList(list) },
          ]}
        />
      </header>

      <SortableContext
        id={listKey(list.id)}
        items={list.cards.map((c) => cardKey(c.id))}
        strategy={verticalListSortingStrategy}
      >
        <ol ref={setNodeRef} className={isOver ? 'lane-cards is-over' : 'lane-cards'}>
          {list.cards.map((card, cardIndex) => (
            <CardItem
              key={card.id}
              card={card}
              place={{ index: cardIndex, count, listIndex: index, otherLists }}
              actions={actions}
              dragDisabled={dragDisabled}
            />
          ))}
        </ol>
      </SortableContext>

      <AddForm
        triggerLabel="Add a card"
        fieldLabel="Card title"
        submitLabel="Add card"
        maxLength={500}
        onAdd={(title) => actions.addCard(list, title)}
      />
    </section>
  )
}
