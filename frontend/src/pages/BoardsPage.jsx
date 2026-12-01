import { useEffect, useState } from 'react'
import { Link } from 'react-router'

import { api } from '../api.js'
import InlineEdit from '../components/InlineEdit.jsx'
import { focusSoon, usePageTitle } from '../components/utils.js'

export default function BoardsPage() {
  const [boards, setBoards] = useState(null)
  const [notice, setNotice] = useState(null) // {text, n}: n changes so a repeat is re-read
  const [said, setSaid] = useState('')
  const [name, setName] = useState('')
  const [editing, setEditing] = useState(null)

  usePageTitle('Your boards')

  const showError = (text) => setNotice((n) => ({ text, n: (n?.n ?? 0) + 1 }))

  useEffect(() => {
    api.boards().then(setBoards, (err) => setNotice({ text: err.message, n: 1 }))
  }, [])

  async function create(event) {
    event.preventDefault()
    const trimmed = name.trim()
    if (!trimmed) return
    try {
      const board = await api.createBoard(trimmed)
      setBoards((prev) => [...prev, board])
      setName('')
      setSaid(`Created the board "${board.name}".`)
    } catch (err) {
      showError(err.message)
    }
  }

  async function rename(board, newName) {
    try {
      const saved = await api.renameBoard(board.id, newName)
      setBoards((prev) => prev.map((b) => (b.id === saved.id ? saved : b)))
      setSaid(`Renamed the board to "${saved.name}".`)
    } catch (err) {
      showError(err.message)
    }
  }

  async function remove(board) {
    if (!window.confirm(`Delete "${board.name}" and all its lists and cards?`)) return
    const index = boards.findIndex((b) => b.id === board.id)
    try {
      await api.deleteBoard(board.id)
      setBoards((prev) => prev.filter((b) => b.id !== board.id))
      setSaid(`Deleted the board "${board.name}".`)
      // Focus the board that took its place, or the one above, or the name field.
      focusSoon(() => {
        const links = document.querySelectorAll('.ledger-name')
        return links[Math.min(index, links.length - 1)] ?? document.getElementById('new-board-name')
      })
    } catch (err) {
      showError(err.message)
    }
  }

  return (
    <main className="page narrow">
      <h1 className="page-title">Your boards</h1>

      <form className="new-board" onSubmit={create}>
        <label className="visually-hidden" htmlFor="new-board-name">
          Board name
        </label>
        <input
          id="new-board-name"
          placeholder="Name a new board"
          maxLength={200}
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <button type="submit" className="button button-primary" disabled={!name.trim()}>
          Create board
        </button>
      </form>

      <p className="visually-hidden" role="status">
        {said}
      </p>

      {notice && (
        <p key={notice.n} className="banner" role="alert">
          {notice.text}{' '}
          <button type="button" className="link-button" onClick={() => setNotice(null)}>
            Dismiss
          </button>
        </p>
      )}

      {boards === null && !notice && <p className="page-status">Loading your boards…</p>}
      {boards?.length === 0 && (
        <p className="empty">No boards yet. Name your first one above to get started.</p>
      )}

      {boards?.length > 0 && (
        <ul className="ledger">
          {boards.map((board) => (
            <li key={board.id} className="ledger-row" data-board-id={board.id}>
              {editing === board.id ? (
                <InlineEdit
                  value={board.name}
                  label="Board name"
                  maxLength={200}
                  className="ledger-edit"
                  onSave={(newName) => rename(board, newName)}
                  onDone={(byKey) => {
                    setEditing(null)
                    if (byKey) {
                      focusSoon(() =>
                        document.querySelector(`[data-board-id="${board.id}"] .rename-board`),
                      )
                    }
                  }}
                />
              ) : (
                <Link to={`/boards/${board.id}`} className="ledger-name">
                  {board.name}
                </Link>
              )}
              <div className="row-actions">
                <button
                  type="button"
                  className="button button-quiet rename-board"
                  onClick={() => setEditing(board.id)}
                  aria-label={`Rename ${board.name}`}
                >
                  Rename
                </button>
                <button
                  type="button"
                  className="button button-quiet button-danger"
                  onClick={() => remove(board)}
                  aria-label={`Delete ${board.name}`}
                >
                  Delete
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </main>
  )
}
