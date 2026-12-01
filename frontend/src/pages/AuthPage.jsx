import { useState } from 'react'
import { Link, Navigate, useLocation } from 'react-router'

import { useAuth } from '../auth.jsx'
import { usePageTitle } from '../components/utils.js'

const COPY = {
  login: {
    title: 'Log in to Lanes',
    submit: 'Log in',
    busy: 'Logging in…',
    switchText: 'New here?',
    switchLink: 'Create an account',
    switchTo: '/signup',
  },
  signup: {
    title: 'Create your Lanes account',
    submit: 'Create account',
    busy: 'Creating account…',
    switchText: 'Already have an account?',
    switchLink: 'Log in',
    switchTo: '/login',
  },
}

export default function AuthPage({ mode }) {
  const { user, login, signup } = useAuth()
  const location = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const copy = COPY[mode]
  usePageTitle(copy.submit)

  if (user) return <Navigate to={location.state?.from?.pathname ?? '/'} replace />

  async function submit(event) {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      await (mode === 'login' ? login : signup)(email, password)
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  return (
    <main className="page auth">
      <h1 className="auth-title">{copy.title}</h1>
      <form className="auth-form" onSubmit={submit}>
        <label className="field">
          <span>Email</span>
          <input
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </label>
        <label className="field">
          <span>Password</span>
          <input
            type="password"
            autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
            required
            minLength={mode === 'signup' ? 8 : undefined}
            maxLength={128}
            aria-describedby={mode === 'signup' ? 'password-hint' : undefined}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          {mode === 'signup' && (
            <small id="password-hint" className="field-hint">
              At least 8 characters.
            </small>
          )}
        </label>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" className="button button-primary" disabled={busy}>
          {busy ? copy.busy : copy.submit}
        </button>
      </form>
      <p className="auth-switch">
        {copy.switchText}{' '}
        <Link to={copy.switchTo} state={location.state}>
          {copy.switchLink}
        </Link>
      </p>
    </main>
  )
}
