import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { Navigate, useLocation } from 'react-router'

import { api, setSessionExpiredHandler } from './api.js'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  // undefined: still asking the server; null: logged out; object: the user.
  const [user, setUser] = useState(undefined)
  // True after a deliberate logout, so the next login doesn't return to the old page.
  const [loggedOut, setLoggedOut] = useState(false)

  useEffect(() => {
    setSessionExpiredHandler(() => setUser(null))
    api.me().then(setUser, () => setUser(null))
  }, [])

  const login = useCallback(async (email, password) => {
    const signedIn = await api.login(email, password)
    setLoggedOut(false)
    setUser(signedIn)
  }, [])
  const signup = useCallback(async (email, password) => {
    const created = await api.signup(email, password)
    setLoggedOut(false)
    setUser(created)
  }, [])
  const logout = useCallback(async () => {
    try {
      await api.logout()
    } finally {
      setLoggedOut(true)
      setUser(null)
    }
  }, [])

  const value = useMemo(
    () => ({ user, loggedOut, login, signup, logout }),
    [user, loggedOut, login, signup, logout],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  return useContext(AuthContext)
}

/** Only for logged-in users; everyone else goes to /login. */
export function RequireAuth({ children }) {
  const { user, loggedOut } = useAuth()
  const location = useLocation()
  if (user === undefined) return <p className="page-status">Loading…</p>
  if (user === null) {
    return <Navigate to="/login" replace state={loggedOut ? undefined : { from: location }} />
  }
  return children
}
