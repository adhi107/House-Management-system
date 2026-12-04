import { useId, useState, type FormEvent } from 'react'
import { KeyRound } from 'lucide-react'
import { getApiErrorMessage } from '../../api/client'
import { useAuth } from '../../contexts/AuthContext'
import { useToast } from '../../contexts/ToastContext'

export function ChangePasswordForm({ temporary = false }: { temporary?: boolean }) {
  const { changePassword } = useAuth()
  const { success } = useToast()
  const id = useId()
  const [current, setCurrent] = useState('')
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [message, setMessage] = useState('')
  const [saving, setSaving] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (password !== confirmation) {
      setMessage('The new passwords must match.')
      return
    }
    if (password.length < 8 || !password.trim() || new TextEncoder().encode(password).length > 72) {
      setMessage('Use at least 8 characters and at most 72 UTF-8 bytes.')
      return
    }
    setSaving(true)
    setMessage('')
    try {
      await changePassword(current, password)
      setCurrent('')
      setPassword('')
      setConfirmation('')
      success('Password updated')
    } catch (error) {
      setMessage(getApiErrorMessage(error, 'Could not update the password. Try again.'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <form className="account-form" onSubmit={submit}>
      <div className="account-field">
        <label className="input-label" htmlFor={id + '-current'}>{temporary ? 'Temporary password' : 'Current password'}</label>
        <input id={id + '-current'} className="input" type="password" autoComplete="current-password" value={current} onChange={event => setCurrent(event.target.value)} required />
      </div>
      <div className="account-field">
        <label className="input-label" htmlFor={id + '-new'}>New password</label>
        <input id={id + '-new'} className="input" type="password" autoComplete="new-password" value={password} onChange={event => setPassword(event.target.value)} minLength={8} required />
      </div>
      <div className="account-field">
        <label className="input-label" htmlFor={id + '-confirm'}>Confirm new password</label>
        <input id={id + '-confirm'} className="input" type="password" autoComplete="new-password" value={confirmation} onChange={event => setConfirmation(event.target.value)} required />
      </div>
      {message && <p className="account-error" role="alert">{message}</p>}
      <button type="submit" className="btn btn-primary btn-full" disabled={saving}>
        <KeyRound size={17} aria-hidden="true" />
        {saving ? 'Updating…' : temporary ? 'Set password and continue' : 'Update password'}
      </button>
    </form>
  )
}
