import { useEffect, useRef } from 'react'
import { Link, Route, Routes, useLocation } from 'react-router'

import { RequireAuth, useAuth } from './auth.jsx'
import { usePageTitle } from './components/page.js'
import AuthPage from './pages/AuthPage.jsx'
import BoardPage from './pages/BoardPage.jsx'
import BoardsPage from './pages/BoardsPage.jsx'

function TopBar() {
  const { user, logout } = useAuth()
  return (
    <header className="topbar">
      <Link to="/" className="brand">
        Lanes
      </Link>
      {user && (
        <div className="topbar-user">
          <span className="topbar-email">{user.email}</span>
          <button type="button" className="button button-quiet-dark" onClick={logout}>
            Log out
          </button>
        </div>
      )}
    </header>
  )
}

function NotFound() {
  usePageTitle('Page not found')
  return (
    <main className="page narrow">
      <h1 className="page-title">Nothing here</h1>
      <p>
        This page doesn't exist. <Link to="/">Go to your boards</Link>.
      </p>
    </main>
  )
}

/** After moving to another page (not on the first load), put focus on the new page's
 * heading, as a full page load would, so screen readers announce where you are. */
function useFocusHeadingOnNavigate() {
  const { pathname } = useLocation()
  const firstLoad = useRef(true)
  useEffect(() => {
    if (firstLoad.current) {
      firstLoad.current = false
      return
    }
    // The board page fetches its data first; try again briefly until a heading shows.
    let tries = 0
    const timer = setInterval(() => {
      const heading = document.querySelector('main h1')
      if (heading || ++tries > 20) {
        clearInterval(timer)
        if (heading) {
          heading.setAttribute('tabindex', '-1')
          heading.focus()
        }
      }
    }, 50)
    return () => clearInterval(timer)
  }, [pathname])
}

export default function App() {
  useFocusHeadingOnNavigate()
  return (
    <>
      <TopBar />
      <Routes>
        <Route path="/login" element={<AuthPage mode="login" />} />
        <Route path="/signup" element={<AuthPage mode="signup" />} />
        <Route
          path="/"
          element={
            <RequireAuth>
              <BoardsPage />
            </RequireAuth>
          }
        />
        <Route
          path="/boards/:boardId"
          element={
            <RequireAuth>
              <BoardPage />
            </RequireAuth>
          }
        />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </>
  )
}
