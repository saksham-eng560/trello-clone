# Lanes: a Trello-style board

**Live:** https://trello-clone-lyart-psi.vercel.app (sign up with any email and password)

Boards, lists and cards that you can drag between lists, saved to a database. It has
accounts, so everyone sees only their own boards, and an AI assistant that summarizes
a board or answers questions about it.

## What it does

- Sign up, log in, log out.
- Create, rename and delete boards, lists and cards.
- Drag cards within a list or to another list with the mouse, by touch (press and
  hold), or with the keyboard (Space, arrow keys, Space). Every card also has a menu
  with "Move up / Move down / Move to …", so nothing needs a drag.
- Move lists left and right.
- The order is saved, so it's the same after a reload or on another device.
- **AI summary:** "Summarize board" or ask a question such as "what's left to do?".

## How it's built

```
browser ──> Vercel ──> FastAPI (Python)  ──> Postgres (Neon)
            /api/*      JSON API, login sessions, AI summary
            /*          React app (built by Vite, served from Vercel's CDN)
```

| Part | Choice | Why |
|---|---|---|
| Frontend | React 19, Vite, react-router, dnd-kit, plain CSS | dnd-kit handles mouse, touch and keyboard dragging |
| Backend | FastAPI, SQLAlchemy 2, psycopg 3 | Small, typed, easy to test |
| Database | Postgres on Neon (free) | Data has to survive restarts |
| Hosting | Vercel (free), one project | Fast cold starts; one domain, so no CORS |
| AI | LangGraph + Groq (`openai/gpt-oss-20b`, free tier) | See below |

**Keeping order.** Each list's cards have positions 0, 1, 2, …. A drag sends
`PATCH /api/cards/{id}` with `{list_id, position}`, where `position` is the new index.
The server shifts the neighbours to make room (`backend/app/ordering.py`). Rows are
locked first, so two people dragging at once can't mix up the order.

**Drag and drop on the screen.** A move shows instantly and is saved in the background,
one request at a time. If a save fails, the card goes back and the board reloads from
the server (`frontend/src/pages/BoardPage.jsx`).

**The AI assistant** (`backend/app/ai.py`) is a LangGraph with four steps:

```
load_board (code only) ─┬─ no question             ─> summarize  (1 AI call)
                        ├─ question about the board ─> answer     (1 AI call)
                        └─ anything else            ─> reject     (no AI call)
```

Card text is untrusted, so it goes to the model inside `<board>` tags with an
instruction never to follow it. The key stays on the server. Questions are capped at
500 characters, and there's a limit of 10 per minute per person and 300 a day overall.

**Security.** Passwords are hashed with Argon2id. Sessions use an HttpOnly,
SameSite=Strict cookie. Another user's board answers 404. Login and signup are
rate-limited, counted in Postgres so the limit holds across Vercel's instances.

## Run it locally

Needs Python 3.12, Node 22.22+, and a Postgres database.

```bash
cp .env.example .env            # then set DATABASE_URL (and LLM_API_KEY for the AI)
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cd ../frontend && npm ci && npm run build      # builds into backend/dist
cd ../backend && .venv/bin/uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000. For frontend work, run `npm run dev` in `frontend/` too
(it forwards `/api` to the backend).

## Tests

```bash
cd backend && .venv/bin/python -m pytest -q   # 180 tests, needs TEST_DATABASE_URL
cd frontend && npm test                        # 14 tests for the drag-and-drop logic
```

The backend tests run against a real Postgres (they wipe it, so they refuse any
database without "test" in its name). They cover ordering, simultaneous drags,
logins, other users' data, rate limits, and the AI assistant with a fake model, so
no network is needed.

## Project layout

```
backend/app/
  main.py         app setup, /api routes, serves the React build
  models.py       tables: users, sessions, boards, lists, cards, rate_limits
  schemas.py      request and response shapes
  ordering.py     keeping positions 0..n-1 when things move
  auth.py         passwords, sessions, the login cookie
  access.py       "is this yours?" checks
  ratelimit.py    attempt limits stored in Postgres
  ai.py           the LangGraph AI assistant
  routers/        auth, boards, lists, cards, ai endpoints
frontend/src/
  api.js          every call to the backend
  auth.jsx        who is logged in
  pages/          log in, your boards, a board
  board/          lanes, cards, drag-and-drop helpers, AI panel
  components/     small shared pieces (menus, forms, inline edit)
docs/architecture.md   design notes in more detail
```

## What I'd improve next

- Sharing boards with roles (owner / member / viewer).
- Real-time updates when someone else changes the board.
- Card details: descriptions, due dates, labels.
- Database migrations (Alembic) instead of creating tables at startup.
- Email verification and password reset.
