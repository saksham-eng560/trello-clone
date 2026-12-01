# Architecture

**Lanes**, a Trello-style board: a **React** app (Vite, dnd-kit) on a **FastAPI + SQLAlchemy 2
(sync) + psycopg 3 + Postgres** API.
In production it runs on Vercel (Hobby) as a Python function in `iad1`
(Washington, D.C.), next to Neon's free Postgres in AWS us-east-1. Vite builds the React
app into `backend/dist`, which FastAPI serves (`app.frontend`) and Vercel moves to its
CDN. One domain, so the cookie is first-party and there is no CORS.

```
browser ──HTTPS──> Vercel ──> FastAPI function(s), iad1 ──SQLAlchemy/psycopg──> Postgres (Neon, us-east-1)
                   /api/...   JSON API
                   /*         React app (CDN; index.html for client routes)
```

Vercel may run **several instances at once** and creates and freezes them as traffic
comes and goes. So nothing that must hold across requests lives in process memory:
sessions and rate-limit counters are rows in Postgres.

## Files

| File | Responsibility |
|---|---|
| `backend/app/main.py` | App object; every route under `/api`; `create_all` on startup |
| `backend/app/config.py` | Settings from env / `<repo>/.env`; normalises DB URLs to psycopg 3 |
| `backend/app/db.py` | Engine (pre-ping, small pool, no auto-prepare for PgBouncer), session per request |
| `backend/app/models.py` | `boards`, `lists`, `cards` tables and their integrity constraints |
| `backend/app/schemas.py` | Request/response bodies, validation limits |
| `backend/app/ordering.py` | Dense positions, moves, gap closing, row locking (no HTTP code) |
| `backend/app/auth.py` | Password hashing (Argon2id), sessions, the session cookie, `CurrentUser` dependency |
| `backend/app/access.py` | Ownership lookups `own_board`, `own_list`, `own_card` (other users' data → 404), plus the 404/409 helpers |
| `backend/app/ratelimit.py` | Per-client limits counted in Postgres, keyed on the client IP (login, signup, AI) |
| `backend/app/ai.py` | The AI assistant: a 4-step LangGraph (load board, route, summarize/answer, reject) calling Groq |
| `backend/app/routers/*.py` | HTTP endpoints: validate, check ownership, lock, call `ordering`, commit |
| `backend/tests/` | 166 tests against a real Postgres (see Testing) |
| `frontend/src/api.js` | The only place that talks to the API: relative `/api` URLs, both error shapes normalised, a 401 on a data call means "logged out" |
| `frontend/src/auth.jsx` | Who is logged in (asks `/api/auth/me` on load); `RequireAuth` sends everyone else to `/login` and back |
| `frontend/src/pages/` | Log in / sign up, the boards ledger, the board page |
| `frontend/src/board/` | Lanes, cards, drag and drop: `moves.js` (moving cards and lists, unit-tested; also the arrow-key handling) |
| `frontend/src/components/` | Inline edit, add forms, the list menu, icons |
| `frontend/src/styles.css` | The whole look: tokens, layout, focus, small screens, reduced motion |

## Data model

```
users   (id, email UNIQUE lower-case, password_hash)
sessions(id, token_hash UNIQUE, user_id → users ON DELETE CASCADE, expires_at)
boards(id, owner_id → users ON DELETE CASCADE, name)
lists (id, board_id → boards ON DELETE CASCADE, name, position)   UNIQUE(board_id, position) DEFERRABLE
cards (id, list_id  → lists  ON DELETE CASCADE, title, position)  UNIQUE(list_id, position)  DEFERRABLE
CHECK (position >= 0) on both
```

`position` is **dense**: the lists of a board are always `0..n-1`, and so are the
cards of a list. A wrong position is impossible to store twice: the unique
constraint is the safety net under the application logic.

## API

All bodies are JSON. Text is trimmed; blank text is a 422. Unknown fields are a 422,
so a typo cannot be silently ignored.

Every route except `/api/health` and the four `/api/auth/*` routes needs a
logged-in session (401 `{"detail":"Not logged in"}` otherwise), and only ever sees
the current user's boards. Another user's board, list or card is a 404, the same
as one that does not exist.

| Method & path | Body | Success | Errors |
|---|---|---|---|
| `GET /api/health` | | 200 `{"status":"ok"}` (no DB access, no login) | |
| `POST /api/auth/signup` | `{email, password}` (8–128 chars) | 201 `{id, email}` + session cookie | 409 taken, 422, 429, 503 |
| `POST /api/auth/login` | `{email, password}` | 200 `{id, email}` + session cookie | 401 `Wrong email or password`, 422, 429, 503 |
| `POST /api/auth/logout` | | 204, cookie cleared, session row deleted | |
| `GET /api/auth/me` | | 200 `{id, email}` | 401 |
| `GET /api/boards` | | 200 `[{id, name}]` (yours), by id | |
| `POST /api/boards` | `{name}` (1–200) | 201 `{id, name}` | 422 |
| `GET /api/boards/{id}` | | 200 `{id, name, lists:[{id, board_id, name, position, cards:[{id, list_id, title, position}]}]}`, all ordered | 404, 422 |
| `PATCH /api/boards/{id}` | `{name}` | 200 `{id, name}` | 404, 422 |
| `DELETE /api/boards/{id}` | | 204 (cascades to lists and cards) | 404, 422 |
| `POST /api/lists` | `{board_id, name}` | 201 list, appended last | 404 board, 422 |
| `PATCH /api/lists/{id}` | `{name?, position?}` | 200 list | 404, 422 |
| `DELETE /api/lists/{id}` | | 204 (cascades to cards, closes the gap) | 404, 422 |
| `POST /api/cards` | `{list_id, title}` (1–500) | 201 card, appended last | 404 list, 422 |
| `PATCH /api/cards/{id}` | `{title?, list_id?, position?}` | 200 card | 404 card/list, 409, 422 |
| `DELETE /api/cards/{id}` | | 204 (closes the gap) | 404, 409, 422 |

Interactive docs: `/api/docs`. Ids above 2³¹−1 or below 1 are a 422, because the
columns are 32-bit and Postgres would otherwise fail the query (a 500).

### The move contract (what drag-and-drop sends)

`PATCH /api/cards/{id}` with `{"list_id": L, "position": i}` means: put the card
in list `L` at **index `i`** of that list's final order. That is exactly what dnd-kit
reports, so the client never invents position numbers.

* `i` past the end means "last". `position` without `list_id` reorders within the
  current list.
* `list_id` without `position` appends to the end of *another* list. For the card's
  own list it is a no-op, so PATCHing a whole card object never reorders it.
* A PATCH may combine a move with a new `title`.
* The response is only the moved card. Neighbours were shifted on the server. The
  client either applies the same move locally (optimistic update) or refetches
  `GET /api/boards/{id}`. **On any non-2xx response the client must refetch.**

Worked example, list `[a, b, c, d]`:

| Request on `a` | Server steps | Result |
|---|---|---|
| `{position: 2}` | close the gap after `a` → `b0 c1 d2`; open slot 2 → `d3`; `a = 2` | `[b, c, a, d]` |
| `{list_id: Done, position: 0}`, Done = `[x]` | close the gap in Todo; shift `x` → 1; `a` → (Done, 0) | Todo `[b, c, d]`, Done `[a, x]` |

### Error shapes (normalised in `frontend/src/api.js`)

* 401, 404, 409, 429 and 503: `{"detail": "Card 7 not found"}`, where `detail` is a **string**.
* 422 (FastAPI default): `{"detail": [{"loc": [...], "msg": "...", "type": "..."}]}`, where `detail` is a **list**.
* An unexpected 500 is plain text, not JSON.

Normalise this in one place: `typeof detail === "string" ? detail : detail.map(e => e.msg).join("; ")`,
and fall back to the status text when the body is not JSON.

## Authentication

* **Passwords:** Argon2id at OWASP's minimum profile (19 MiB, 2 passes). At most two
  hashes run at once, which protects the 512 MB instance. A request that waits more
  than 5 s for a slot gets a 503 rather than holding a worker thread. Emails are
  trimmed and lower-cased. Passwords are never trimmed.
* **Sessions:** a 256-bit random token lives in a `session` cookie: `HttpOnly`,
  `SameSite=Strict`, `Secure` when the request came over HTTPS (on Vercel, the
  uvicorn that runs the app reads `X-Forwarded-Proto`), and lasting 30 days.
  * The database stores only `sha256(token)`, so a leaked table cannot log anyone in.
  * Logout deletes that one row, so the token is revoked at once and other devices
    stay logged in.
  * Expired rows are purged at every login.
  * Server-side sessions were chosen over a JWT because they can be revoked and
    need no signing secret to manage.
* **Enumeration:**
  * Login gives the same 401 for an unknown email and a wrong password.
  * An unknown email still runs one hash, so response timing gives nothing away.
  * Signup does reveal a taken email (409). That is the usual trade-off without
    email verification.
* **Rate limits:** signup 5/min and login 10/min per client IP, answering 429 with
  `Retry-After` (60 s after the first attempt).
  * Counted in Postgres (`rate_limits`, one row per limit and client) by a single
    `INSERT … ON CONFLICT DO UPDATE`. That makes the count exact even when requests
    land on different Vercel instances at the same moment. A counter in memory would
    give each instance its own 10 tries, and every deploy would reset it.
  * The check commits on its own before the route runs, so a failed login still counts.
  * The IP is the **last** `X-Forwarded-For` entry. Vercel replaces that header with
    the client's address, so on Vercel it is the only entry. (Behind a proxy that
    appends instead, the first entries are whatever the client typed.)
  * Windows over an hour old are deleted as requests come in.
* **CSRF:** `SameSite=Strict` stops other sites from sending the cookie. Writes also
  need a JSON body, which a cross-site form cannot send without a CORS preflight,
  and there is no CORS. No GET changes state.
* **422 bodies** no longer echo the submitted input, so a rejected password is never
  sent back.

**How the React app uses this:**
* The HTML is public. On load, call `GET /api/auth/me`: a 200 means show the app, a
  401 means show the login form.
* Treat a 401 from any *data* call as "logged out". Do **not** apply that handling to
  `POST /api/auth/login` and `/signup`, whose 401/409/422 must reach the form.
* Plain-http development through Vite's proxy gets a non-`Secure` cookie, which
  browsers store on `localhost`.

## Concurrency

Two requests that shift the same siblings at the same time would corrupt the
order. Writes therefore take row locks (`SELECT ... FOR UPDATE`) before shifting:

| Operation | Locks, in this order |
|---|---|
| Create/move/delete card | the list row(s) involved, ascending id |
| Reorder/delete list | the board row, then **all** the board's list rows, ascending id |
| Create list | the board row |
| Delete board | the board row, then all its list rows, ascending id; then the cascade |

**Why all list rows for list operations?** Shifting list positions UPDATEs, and so
locks, the other list rows, in storage order. A card move holding those rows in id
order could then deadlock with it. The mixed concurrency test found this
(about 1 run in 5) before the rule existed. With the rule, list rows are only ever
taken in ascending id, so there is no lock cycle.

After getting its locks, a request **re-reads** the row it is changing, because
another request may have changed it in the meantime:

* The card was moved to a list we did not lock: **409** "moved by another request; reload and retry".
* The card or list was deleted: **404**.

`tests/test_invariants.py` reproduces each of these races deterministically. It
holds a lock from a second connection, waits until the request blocks, changes
the data, then releases. Mutation checks confirmed the tests fail if the locks,
the re-read, the 409 check or a parent filter is removed.

## Frontend

Routes (react-router 8): `/login`, `/signup`, `/` (your boards), `/boards/:boardId`. All but
the first two need a session; a logged-out visitor is sent to `/login` and back afterwards.

**Drag and drop** (dnd-kit 6, the "multiple containers" pattern):

1. On pick-up, the page keeps a copy of all lists (`dragStart`).
2. While the card is over another list, it is moved into that list in local state, so the
   cards there make room (`handleDragOver`).
3. On drop, a reorder inside one list is applied, then `moveRequest` compares the copy with
   the new state and sends `PATCH /api/cards/{id}` with `{list_id, position}` (the final
   index), or nothing if the card ended where it started.
4. The screen updates at once (optimistic). The request joins a queue, so saves reach
   the server one at a time, in the order the moves were made.
5. If a save fails, a banner says so. The move is undone on screen at once only if
   nothing else has changed since (restoring an older copy would also undo later moves);
   either way the board is reloaded from the server, but only once the queue is empty,
   so the reload cannot hide moves still waiting to be sent. Only the newest reload's
   answer is used. If the reload fails too, the banner says the board may be out of
   date, offers "Reload board", and dragging is paused until it succeeds.

The same queue carries list moves and the card menu's moves.

**Moving without dragging** (WCAG 2.5.7): every card has a menu with Move up, Move down
and "Move to *list*" for each other list, and every list has Move left / Move right.
Focus stays with the moved item, and each action is announced.

Mouse: drag after moving 5 px (a click opens the title for editing). Touch: press for
200 ms, so a swipe still scrolls the board. Keyboard: focus a card, Space to lift, ↑/↓
within the list, ←/→ to the next list (including an empty one), Space to drop, Escape to
cancel; each step is announced to screen readers. Each page sets its own title, and
moving to another page puts focus on its heading.

**Serving:** `serve_frontend` registers `backend/dist` with `app.frontend()` after every
API route, so the API always wins. A browser page load of an unknown path gets
`index.html` (client routes survive a reload); a `fetch()` to an unknown `/api` path still
gets a JSON 404. Without a build (tests, API-only work) no frontend routes exist.

**Look:** "Lanes" borrows the factory-floor kanban vernacular: ink and paper, IBM Plex Sans
(Condensed for list and board titles), and signal yellow only for the primary action, the
drop target and the lifted card. Focus rings are ink on light surfaces and yellow on dark
ones, so they keep 3:1 contrast everywhere.

## Testing

```
cd backend && .venv/bin/python -m pytest -q     # 166 API tests (needs TEST_DATABASE_URL)
cd frontend && npm test                          # 14 unit tests: board-state logic, error messages
```

For local work: `npm run dev` in `frontend/` (Vite proxies `/api` to uvicorn on :8000), or
`npm run build` and open the app straight from uvicorn.

The suite needs `TEST_DATABASE_URL` (see `.env.example`). It wipes that database,
so it refuses to run unless the database name contains `test` and differs from
`DATABASE_URL`. It passes on Postgres 16, on Postgres 18, and on Postgres 18 behind
PgBouncer in transaction mode (Neon's setup), in 11–13 s each.

Two lessons from running it against Neon from far away:

* **Count requests, not seconds.** The rate limit is a 60 s window. Over a slow link,
  eleven logins took longer than that, so the window reset mid-test. The tests now
  freeze the limiter's clock (`limiter_clock` in `conftest.py`, which replaces
  `app.ratelimit._now`) and move it on explicitly.
* **`pg_stat_activity` is a per-transaction snapshot.** The race tests poll it to see
  when a request is blocked. They must end the transaction between polls, or they keep
  re-reading the first, stale picture. Directly connected, the request was always
  blocked before the first poll, which hid the bug; through PgBouncer it was not.

Against Neon the suite takes over an hour from India (about 0.25 s per round trip),
and the route there sometimes drops connections for half a minute. A test that fails
with `OperationalError` there failed on the network, not on the code: rerun it.

## Neon and Vercel specifics

* `pool_pre_ping=True`, `pool_recycle=300`: Neon scales to zero after 5 idle minutes and drops connections.
* `prepare_threshold=None`: Neon's pooled URL is PgBouncer in transaction mode, so there are no server-side prepared statements.
* `connect_timeout=10`, a pool of 5 + 5 overflow per instance. Neon's pooler (PgBouncer) allows 10,000 client connections, so many instances are fine.
* TCP keepalives (probe after 30 s idle, 3 × 10 s) and, on Linux, `tcp_user_timeout=60s`.
  Found on the Neon test run: the network dropped a connection silently mid-query,
  and with no keepalives the client waited for the reply for over an hour.
  `pool_pre_ping` cannot help there, because it only checks a connection at checkout.
  This only catches a network that has gone silent. A slow query on a healthy
  connection is not bounded, because there is no `statement_timeout`.
* `/api/health` does not touch the DB, so health checks never keep Neon awake.
* Vercel project: Root Directory `backend`, framework preset FastAPI (it finds `app` in
  `app/main.py`), `backend/vercel.json` pins the region to `iad1` and caps a request at 30 s.
* `backend/vercel.json` `buildCommand` builds the React app (`cd ../frontend && npm ci &&
  npm run build`). Vercel's Python builder runs it after installing the Python packages
  and before its FastAPI step looks for `app.frontend()` and moves those files to the CDN
  (checked in the builder's source, `@vercel/python` 35.0.0).
* Dependencies come from `backend/requirements.txt`. There is deliberately **no**
  `pyproject.toml` in `backend/`: Vercel's build reads one before `requirements.txt`,
  and one without a dependency list makes it install nothing (the build still passes,
  then every request fails on `import fastapi`). pytest and ruff settings live in
  `pytest.ini` and `ruff.toml` instead.
* Python 3.12 is pinned by `backend/.python-version`. Vercel only reads that file inside
  `backend/`, so a pin at the repo root would be ignored.
* Startup (`create_all`) runs once per instance, at its cold start.
* `DATABASE_URL` (Neon's pooled string) is set in the Vercel project's environment
  variables, never in the repo.

## AI assistant

`POST /api/boards/{id}/ai` with `{}` (summary) or `{"question": "..."}` (max 500
characters) returns `{reply, kind}`, where `kind` is `summary`, `answer` or `off_topic`.

* `load_board` reads the board with plain code (only the user's own) and writes it as
  short text, capped at 6,000 characters.
* `route` uses rules, no AI: no question means summarize; a question with a board word
  ("done", "left", "progress", …) or a whole list name or card title means answer;
  anything else gets a fixed reply, with no AI call.
* `summarize` / `answer` make the only AI call: Groq `openai/gpt-oss-20b` with low
  reasoning effort and a 20 s timeout. Card text is sent inside `<board>` tags, and the
  system prompt says never to follow instructions found there.
* Errors: no key gives 503 "isn't set up yet"; Groq rate limit gives 503 with
  `Retry-After: 60`; a timeout or other Groq error gives 502. The key is never echoed.
* Limits: 10 a minute per client, 300 a day for the whole app (Groq's free tier allows
  1,000 a day).
* Tests replace `call_llm` with a fake, so they never use the network.

## Decisions and rejected alternatives

| Decision | Why | Rejected |
|---|---|---|
| Dense integer positions + server-side index moves | The client sends what dnd-kit gives; no gaps or float precision to manage; the invariant is easy to test | Client-computed midpoints / gap 1000 (the client must know rank values; collisions; renumbering) · LexoRank (overkill at this size) |
| O(n) neighbour shifts | n = cards in one list (tens); one UPDATE statement | n/a until lists hold thousands of cards |
| Row locks + deferred unique constraint | Correct under concurrent drags; the DB is the final guard | No locking (the concurrency tests fail) · SERIALIZABLE isolation (retries everywhere) |
| All routes under `/api` | The SPA owns every other path, there is one Vite proxy rule, and a typo returns a JSON 404, not `index.html` | API at the root (collides with client routes like `/boards/1`) |
| Sync SQLAlchemy | Simpler to read and explain; FastAPI runs sync endpoints in a threadpool | Async engine |
| `create_all` on startup | No migration tool on a 3-day clock | Alembic (listed as an improvement; schema frozen after Day 2) |
| Rate-limit counters in Postgres | Exact across Vercel instances; no new service or secret; testable with the rest of the suite | In-memory slowapi (per instance on Vercel) · Upstash Redis (another account and secret) · Vercel WAF rule (Hobby allows one, so signup would stay unprotected) |
| Vercel | Functions start in about a second; Render's free instance sleeps after 15 min and takes about a minute to wake | Render free web service (the original plan) |
| Cross-board card moves allowed | Trello allows it; there is no extra query | Forbidding it (the UI never does it anyway) |

## Known limitations (deliberate for a demo)

* No email verification, password reset, "log out everywhere" or account deletion.
  There is no sharing either: a board has exactly one user (roles were the brief's
  other bonus option).
* Rate limits are per IP: many users behind one NAT share a bucket. There is no
  per-email lockout.
* No request-size cap or general rate limit on the board routes (the AI route has one).
* `GET /api/boards` and `GET /api/boards/{id}` are unpaginated.
* `create_all` never alters existing tables. After a model change, recreate the Neon database (there is no real data yet).
* Error bodies have two shapes (see above).
