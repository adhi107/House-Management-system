import { useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowRight, DoorOpen, Eye, EyeOff, LockKeyhole, UserRound } from 'lucide-react'
import { authApi, getApiErrorMessage } from '../../api/client'
import { useAuth } from '../../contexts/AuthContext'
import { PortalBrandMark } from '../../components/branding/PortalBrandMark'
import { ThemeToggle } from '../../components/ui/ThemeToggle'
import type { PortalBrand } from '../../types'
import './LoginPage.css'

export default function LoginPage() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const ownerLink = params.get('owner')
  const invite = ownerLink ?? params.get('invite')
  const isOwnerLink = ownerLink !== null
  const [brand, setBrand] = useState<PortalBrand | null>(null)
  const [identifier, setIdentifier] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [showRecovery, setShowRecovery] = useState(false)
  const [message, setMessage] = useState('')
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    let active = true
    setBrand(null)
    if (invite && /^[A-Za-z0-9_-]{32}$/.test(invite)) {
      const requestBrand = isOwnerLink ? authApi.getOwnerPortalBrand : authApi.getPortalBrand
      requestBrand(invite).then(({ data }) => {
        if (active) setBrand(data)
      }).catch(() => {})
    }
    return () => { active = false }
  }, [invite, isOwnerLink])

  async function signIn(loginId: string, loginPassword: string) {
    setMessage('')
    setLoading(true)
    try {
      const user = await login(loginId.trim(), loginPassword)
      const portal = user.role === 'super_admin' ? 'super-admin' : user.role
      navigate(`/${portal}/dashboard`, { replace: true })
    } catch (error) {
      setMessage(getApiErrorMessage(error, 'Could not sign in. Check your connection and try again.'))
    } finally {
      setLoading(false)
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!identifier.trim() || !password) {
      setMessage('Enter your sign-in ID and password.')
      return
    }
    void signIn(identifier, password)
  }

  return (
    <main className="login-screen">
      <div className="login-visual">
        <img className="login-photo" src="/login-architecture.webp" alt="" fetchPriority="high" />
        <PortalBrandMark brand={brand} className="login-brand-bar" />
      </div>
      <div className="login-workspace">
        <div className="login-toolbar">
          <ThemeToggle variant="pill" />
        </div>
        <section className="login-card" aria-labelledby="login-title">
          <h1 id="login-title" className="login-title">Sign in</h1>
          <form className="account-form login-form" onSubmit={submit}>
            <div className="account-field">
              <label htmlFor="login-id" className="input-label">Email or sign-in ID</label>
              <div className="login-input">
                <UserRound size={17} aria-hidden="true" />
                <input
                  id="login-id"
                  className="input"
                  type="text"
                  autoComplete="username"
                  autoCapitalize="none"
                  spellCheck={false}
                  value={identifier}
                  onChange={event => setIdentifier(event.target.value)}
                  required
                  disabled={loading}
                />
              </div>
            </div>
            <div className="account-field">
              <div className="account-field-heading">
                <label htmlFor="login-password" className="input-label">Password</label>
                <button
                  type="button"
                  className="account-text-button"
                  aria-expanded={showRecovery}
                  aria-controls="password-recovery"
                  onClick={() => setShowRecovery(open => !open)}
                >
                  Forgot password?
                </button>
              </div>
              <div className="account-password login-input">
                <LockKeyhole size={17} aria-hidden="true" />
                <input
                  id="login-password"
                  className="input"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  value={password}
                  onChange={event => setPassword(event.target.value)}
                  required
                  disabled={loading}
                />
                <button
                  type="button"
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  onClick={() => setShowPassword(visible => !visible)}
                >
                  {showPassword ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
                </button>
              </div>
            </div>
            <p className="account-note" id="password-recovery" hidden={!showRecovery}>
              Tenants can ask their property owner to issue a new temporary password. Owners can contact their platform administrator.
            </p>
            {message && <p className="account-error" role="alert">{message}</p>}
            <button type="submit" className="btn btn-primary btn-full login-submit" disabled={loading}>
              {loading ? 'Signing in…' : 'Sign in'}
              {!loading && <ArrowRight size={19} aria-hidden="true" />}
            </button>
          </form>
          <Link className="login-book-room" to={ownerLink ? `/book-room?owner=${encodeURIComponent(ownerLink)}` : "/book-room"}>
            <DoorOpen size={17} aria-hidden="true" /> Book my room
          </Link>
        </section>
      </div>
    </main>
  )
}
