import { KeyRound } from 'lucide-react'
import { ChangePasswordForm } from '../../components/auth/ChangePasswordForm'
import { useAuth } from '../../contexts/AuthContext'

export default function TenantPasswordSetupPage() {
  const { logout } = useAuth()

  return (
    <main className="account-screen">
      <section className="account-card" aria-labelledby="setup-title">
        <div className="account-brand-icon"><KeyRound size={24} aria-hidden="true" /></div>
        <h1 id="setup-title">Set your password</h1>
        <p className="account-description">Enter the temporary password from your property owner and choose a new password for your account.</p>
        <ChangePasswordForm temporary />
        <button type="button" className="btn btn-ghost btn-full" onClick={logout}>Sign out</button>
      </section>
    </main>
  )
}
