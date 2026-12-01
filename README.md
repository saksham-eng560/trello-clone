# Lanes: a Trello-style board

**Live:** https://trello-clone-lyart-psi.vercel.app (sign up with any email and password)

Boards, lists and cards that you can drag between lists, saved to a database. Each
person has an account and sees only their own boards, and an AI assistant can
summarize a board or answer questions about it.

## Features

- Sign up, log in, log out.
- Create, rename and delete boards, lists and cards.
- Drag cards within a list or to another list: with the mouse, by touch (press and
  hold), or with the keyboard (Space, arrow keys, Space). Every card also has a menu
  (Move up, Move down, Move to …), so nothing needs a drag.
- Move lists left and right.
- The order is saved, so it's the same after a reload or on another device.
- **AI assistant:** "Summarize board", or ask something like "what's left to do?".

## Tech stack

| Part | Choice |
|---|---|
| Frontend | React 19, Vite, react-router, dnd-kit (drag and drop), plain CSS |
| Backend | Python, FastAPI, SQLAlchemy |
| Database | Postgres on Neon (free) |
| AI | LangGraph + Groq (`openai/gpt-oss-20b`, free tier) |
| Hosting | Vercel (free), frontend and backend in one project |

```
browser ──> Vercel ──> FastAPI (Python)  ──> Postgres (Neon)
            /api/*      JSON API, login sessions, AI assistant
            /*          React app
```

## How it works

**Keeping cards in order.** Each card has a `position`: 0, 1, 2, … inside its list.
When you drop a card, the browser sends `PATCH /api/cards/{id}` with
`{list_id, position}`, the list it landed in and its new index. The server closes the
gap where the card was and opens a gap where it goes (`backend/app/ordering.py`). It
locks the rows first, so two people dragging at the same time can't mix up the order.

**Drag and drop on the screen.** The card moves instantly and the save happens in the
background, one request at a time. If a save fails, the card goes back and a message
says why (`frontend/src/pages/BoardPage.jsx`).

**The AI assistant** (`backend/app/ai.py`) is a LangGraph with four steps:

```
load_board (code only) ─┬─ no question             ─> summarize  (1 AI call)
                        ├─ question about the board ─> answer     (1 AI call)
                        └─ anything else            ─> reject     (no AI call)
```

Off-topic questions never reach the model. Card text is treated as data, not
instructions (it's sent inside `<board>` tags), and the API key stays on the server.
Questions are capped at 500 characters, with a limit of 10 a minute per person and 300
a day overall.

**Security.** Passwords are hashed with Argon2id. Login uses a session cookie that
JavaScript can't read. You can't see or change anyone else's boards (that gives a 404).
Login and signup are rate-limited.

More detail: [docs/architecture.md](docs/architecture.md). Diagrams (open them at
excalidraw.com): `docs/explainer.excalidraw` shows how the site works, the AI graph,
and what happens when you drag a card; `docs/system-design.excalidraw` is the original
sketch.

## Read the code in this order

**Backend** (`backend/app/`)

1. `models.py`: the tables (users, boards, lists, cards).
2. `routers/cards.py`: create, move and delete a card. Start with `update_card`.
3. `ordering.py`: how positions stay 0..n-1 when a card moves.
4. `auth.py` and `access.py`: logging in, and "is this board yours?".
5. `ai.py`: the four-step AI graph.
6. `main.py`: puts it all together and serves the React app.

**Frontend** (`frontend/src/`)

1. `api.js`: every call to the backend.
2. `auth.jsx`: who's logged in.
3. `pages/BoardPage.jsx`: the board, drag and drop, and saving.
4. `board/moves.js`: moving a card or list in the data (plain functions, with tests).
5. `board/Lane.jsx`, `board/CardItem.jsx`, `board/AiPanel.jsx`: a list, a card, the AI box.

## Run it locally

You need Python 3.12, Node 22.22 or newer, and a Postgres database.

```bash
cp .env.example .env              # set DATABASE_URL (and LLM_API_KEY for the AI)
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cd ../frontend && npm ci && npm run build     # builds the React app into backend/dist
cd ../backend && .venv/bin/uvicorn app.main:app --reload
```

Then open http://127.0.0.1:8000. While working on the frontend, also run `npm run dev`
in `frontend/` (it forwards `/api` calls to the backend).

## Tests

```bash
cd backend && .venv/bin/python -m pytest -q   # 181 tests (needs TEST_DATABASE_URL in .env)
cd frontend && npm test                        # 14 tests for the drag-and-drop logic
```

The backend tests use a real Postgres database. They wipe it, so they refuse to run
unless its name contains "test". They cover moving cards, two people dragging at once,
logins, other people's boards, rate limits, and the AI assistant with a fake model, so
no internet is needed.

## Project structure

```
backend/
  app/
    main.py         app setup; all API routes are under /api
    models.py       database tables
    schemas.py      what requests and responses look like
    ordering.py     keeping lists and cards in order
    auth.py         passwords, sessions, the login cookie
    access.py       "is this yours?" checks
    ratelimit.py    limits on login, signup and the AI
    ai.py           the AI assistant (LangGraph + Groq)
    routers/        the endpoints: auth, boards, lists, cards, ai
  tests/            backend tests
frontend/
  src/
    api.js          talks to the backend
    auth.jsx        login state
    pages/          log in, your boards, one board
    board/          lists, cards, drag-and-drop helpers, AI panel
    components/     small reusable pieces (menu, forms, inline edit)
    styles.css      all the styling
docs/               design notes and the original sketch
```

## What I'd improve next

- Sharing boards with roles (owner / member / viewer).
- Real-time updates when someone else changes the board.
- Card details: descriptions, due dates, labels.
- Database migrations (Alembic) instead of creating tables at startup.
- Email verification and password reset.
