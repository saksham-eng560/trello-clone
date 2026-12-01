# Design notes

How Lanes works, in a bit more detail than the README.

```
browser ──HTTPS──> Vercel ──> FastAPI (Python) ──SQLAlchemy──> Postgres (Neon)
                   /api/*     JSON API
                   /*         React app (built by Vite, served from Vercel's CDN)
```

Everything runs on one domain, so the login cookie just works and there's no CORS.
Vercel can run several copies of the backend at once, so anything that has to be
shared (login sessions, rate-limit counters) is stored in Postgres, not in memory.

## Data model

```
users       (id, email UNIQUE, password_hash)
sessions    (id, token_hash UNIQUE, user_id -> users, expires_at)
boards      (id, owner_id -> users, name)
lists       (id, board_id -> boards, name, position)   UNIQUE(board_id, position)
cards       (id, list_id  -> lists,  title, position)  UNIQUE(list_id, position)
rate_limits (bucket, started, hits)
```

Deleting a user, board or list deletes everything under it (ON DELETE CASCADE).

`position` is the order inside the parent, always **0, 1, 2, …** with no gaps. The
unique constraint is a safety net: the database refuses two cards in the same slot. It
is checked at commit, so the server can shift neighbours freely inside one request.

## API

Everything is under `/api`. Interactive docs: `/api/docs`.

| Method and path | Does |
|---|---|
| `POST /api/auth/signup`, `/login`, `/logout`, `GET /api/auth/me` | Accounts and sessions |
| `GET /api/boards`, `POST /api/boards` | Your boards; create one |
| `GET /api/boards/{id}` | One board with its lists and cards, in order |
| `PATCH`, `DELETE /api/boards/{id}` | Rename, delete |
| `POST /api/lists`, `PATCH`, `DELETE /api/lists/{id}` | Create, rename or move, delete a list |
| `POST /api/cards`, `PATCH`, `DELETE /api/cards/{id}` | Create, rename or move, delete a card |
| `POST /api/boards/{id}/ai` | AI summary or answer |

Every route except signup, login and health needs you to be logged in, and you only
ever see your own boards: someone else's board gives the same 404 as one that doesn't
exist. Bad input (blank names, unknown fields, ids out of range) gives a 422.

### Moving a card

A drag sends `PATCH /api/cards/{id}` with `{"list_id": L, "position": i}`: "put this
card in list L at index i". That's exactly what the drag library reports, so the
browser never has to invent position numbers. The server (`ordering.py`):

1. closes the gap where the card was (cards after it move up by one),
2. opens a gap at index i in the target list (cards from i onwards move down by one),
3. puts the card there.

Example, list `[a, b, c, d]`, move `a` to position 2: closing the gap gives `b0 c1 d2`,
opening slot 2 gives `d3`, then `a = 2`, so the list is `[b, c, a, d]`.

Lists move the same way inside a board (`PATCH /api/lists/{id}` with `{position}`).

### Two people dragging at once

Two requests shifting the same list at the same moment could mix up the order. So
before changing anything, a request locks the rows it needs (`SELECT ... FOR UPDATE`),
and the second request waits for the first to finish. Locks are always taken in the
same order (by id), which prevents deadlocks. After getting its locks, a request
re-reads the card; if someone else moved it meanwhile, it answers 409 and the browser
reloads the board. `tests/test_invariants.py` reproduces these races on purpose.

## Frontend

- `api.js` is the only file that calls the backend. It turns every error into one
  readable message, and a 401 on a normal request means "you've been logged out".
- `auth.jsx` asks the server who you are when the page loads; pages that need a login
  send you to `/login` first.
- **Drag and drop** (`pages/BoardPage.jsx` and `board/moves.js`, using dnd-kit):
  1. When you drag over another list, the card moves there on screen so it makes room.
  2. When you drop, the page works out the card's new list and index and shows it
     straight away.
  3. The save (`PATCH`) goes into a queue, so saves reach the server one at a time,
     in order.
  4. If a save fails, the card goes back, a message explains why, and the board
     reloads from the server.
- Every card also has a menu (Move up, Move down, Move to …), and the keyboard works
  too (Space, arrow keys, Space), so you never *have* to drag.

## Login and security

- Passwords are hashed with Argon2id, never stored as text.
- Logging in creates a random session token, kept in an HttpOnly, SameSite=Strict
  cookie (JavaScript can't read it, other sites can't send it). The database stores
  only a hash of the token, and logging out deletes it.
- Login allows 10 tries a minute and signup 5, per IP address. The counts live in
  Postgres so they hold across Vercel's copies of the app.
- A wrong email and a wrong password get the same message and take the same time, so
  nobody can find out which emails have accounts.

## AI assistant

`backend/app/ai.py` is a LangGraph with four steps:

```
load_board (code only) ─┬─ no question             ─> summarize  (1 AI call)
                        ├─ question about the board ─> answer     (1 AI call)
                        └─ anything else            ─> reject     (no AI call)
```

- `load_board` reads your board and writes it as short text (max 6,000 characters).
- `route` uses simple rules: a question counts as "about the board" if it has a word
  like "done", "left" or "progress", or names one of your lists or cards.
- Only `summarize` and `answer` call the model: Groq `openai/gpt-oss-20b`, free tier.
- Card text is written by users, so it's sent inside `<board>` tags and the model is
  told never to follow instructions found there.
- The key stays on the server. Questions are capped at 500 characters. Limits: 10 a
  minute per person and 300 a day for the whole app.
- If the AI isn't set up, is busy or is down, the panel shows a plain message.

## Decisions

| Chose | Instead of | Why |
|---|---|---|
| Positions 0..n-1, server shifts neighbours | Gaps of 1000, or decimal positions | The browser just sends the index it wants; nothing to renumber |
| Row locks | No locking | Without them, two quick drags can corrupt the order (the tests show it) |
| Session cookie | JWT | A session can be revoked at logout; no signing secret to manage |
| Rate limits in Postgres | In memory | Vercel runs several copies of the app |
| Vercel | Render | No one-minute wake-up when the site has been idle |
| One project; FastAPI serves the React build | Two separate sites | One domain: simple cookies, no CORS |
| Creating tables at startup | Migrations (Alembic) | Fine for a three-day project; migrations come next |

## Known limitations

- No email verification, password reset or board sharing.
- Boards aren't paginated, and there are no real-time updates between two open tabs.
- Rate limits are per IP, so people sharing one network share a limit.
- Tables are created at startup; changing a table later needs a migration tool.
