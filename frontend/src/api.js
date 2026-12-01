// Every request goes to the same origin under /api (Vite proxies it in development),
// so the session cookie travels with it and there is no CORS.

export class ApiError extends Error {
  constructor(status, message) {
    super(message)
    this.status = status
  }
}

/** The server sends two error shapes: {detail: "text"} and, for 422,
 * {detail: [{msg, ...}]}. An unexpected 500 may not be JSON at all. */
export function errorMessage(status, body, statusText) {
  const detail = body?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length) return detail.map((e) => e.msg).join('; ')
  if (status >= 500) return 'The server had a problem. Try again in a moment.'
  return statusText || `Request failed (${status})`
}

let onSessionExpired = () => {}

/** Called when a data request gets 401: the session ended, show the login page. */
export function setSessionExpiredHandler(handler) {
  onSessionExpired = handler
}

async function request(method, path, body, { authRoute = false } = {}) {
  let response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, 'Could not reach the server. Check your connection and try again.')
  }
  if (response.status === 204) return null
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    // A 401 from login itself means a wrong password, not an expired session.
    if (response.status === 401 && !authRoute) onSessionExpired()
    throw new ApiError(response.status, errorMessage(response.status, data, response.statusText))
  }
  return data
}

const auth = { authRoute: true }

export const api = {
  me: () => request('GET', '/auth/me', undefined, auth),
  login: (email, password) => request('POST', '/auth/login', { email, password }, auth),
  signup: (email, password) => request('POST', '/auth/signup', { email, password }, auth),
  logout: () => request('POST', '/auth/logout', undefined, auth),

  boards: () => request('GET', '/boards'),
  board: (id) => request('GET', `/boards/${id}`),
  createBoard: (name) => request('POST', '/boards', { name }),
  renameBoard: (id, name) => request('PATCH', `/boards/${id}`, { name }),
  deleteBoard: (id) => request('DELETE', `/boards/${id}`),

  createList: (boardId, name) => request('POST', '/lists', { board_id: boardId, name }),
  updateList: (id, changes) => request('PATCH', `/lists/${id}`, changes),
  deleteList: (id) => request('DELETE', `/lists/${id}`),

  createCard: (listId, title) => request('POST', '/cards', { list_id: listId, title }),
  /** {title?, list_id?, position?}: position is the card's index in the target list. */
  updateCard: (id, changes) => request('PATCH', `/cards/${id}`, changes),
  deleteCard: (id) => request('DELETE', `/cards/${id}`),
}
