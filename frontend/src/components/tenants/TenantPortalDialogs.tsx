import { useState } from 'react'
import { Copy, Eye, EyeOff, KeyRound, RefreshCw } from 'lucide-react'
import { getApiErrorMessage, tenantApi } from '../../api/client'
import { Modal } from '../ui'
import type { Tenant } from '../../types'

export interface TenantCredentials {
  loginId: string
  password?: string
  linkKey?: string | null
}

export function isValidTemporaryPassword(password: string) {
  return password.length >= 8 && !!password.trim() && new TextEncoder().encode(password).length <= 72
}

export function TemporaryPasswordField({ id, value, onChange, error }: {
  id: string
  value: string
  onChange: (password: string) => void
  error?: string
}) {
  const [visible, setVisible] = useState(false)

  function generatePassword() {
    const bytes = crypto.getRandomValues(new Uint8Array(12))
    const password = Array.from(bytes, value => value.toString(16).padStart(2, '0')).join('')
    onChange(password)
    setVisible(true)
  }

  return (
    <div className="account-field">
      <label htmlFor={id} className="input-label">Temporary password</label>
      <div className="temporary-password-row">
        <div className="account-password">
          <input
            id={id}
            className="input"
            type={visible ? 'text' : 'password'}
            autoComplete="new-password"
            spellCheck={false}
            value={value}
            onChange={event => onChange(event.target.value)}
            minLength={8}
            required
            aria-invalid={!!error}
            aria-describedby={id + '-hint'}
          />
          <button type="button" aria-label={visible ? 'Hide temporary password' : 'Show temporary password'} onClick={() => setVisible(show => !show)}>
            {visible ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
          </button>
        </div>
        <button type="button" className="btn btn-secondary" onClick={generatePassword}>
          <RefreshCw size={16} aria-hidden="true" /> Generate
        </button>
      </div>
      <small id={id + '-hint'} className={error ? 'text-danger' : 'text-muted'}>{error || 'At least 8 characters. The tenant will replace it at first sign-in.'}</small>
    </div>
  )
}

export function TenantCredentialsDialog({ credentials, onClose }: {
  credentials: TenantCredentials
  onClose: () => void
}) {
  const [visible, setVisible] = useState(false)
  const [copyStatus, setCopyStatus] = useState('')
  const link = new URL('/login', window.location.origin)
  if (credentials.linkKey) link.searchParams.set('invite', credentials.linkKey)

  async function copyCredentials() {
    try {
      const details = [link.href, `Sign-in ID: ${credentials.loginId}`]
      if (credentials.password) details.push(`Temporary password: ${credentials.password}`)
      await navigator.clipboard.writeText(details.join('\n'))
      setCopyStatus('Login details copied')
    } catch {
      setVisible(true)
      setCopyStatus('Clipboard access is unavailable. Select the login details to copy them.')
    }
  }

  return (
    <Modal isOpen onClose={onClose} title="Tenant login details" maxWidth="460px">
      <div className="account-form">
        {credentials.password && <p className="account-note">Share these details privately. The tenant will choose a new password when they sign in.</p>}
        <div className="account-field">
          <label htmlFor="share-login-link" className="input-label">Sign-in link</label>
          <input id="share-login-link" className="input" value={link.href} onFocus={event => event.target.select()} readOnly />
        </div>
        <div className="account-field">
          <label htmlFor="share-login-id" className="input-label">Sign-in ID</label>
          <input id="share-login-id" className="input" value={credentials.loginId} readOnly />
        </div>
        {credentials.password && <div className="account-field">
          <label htmlFor="share-temp-password" className="input-label">Temporary password</label>
          <div className="account-password">
            <input id="share-temp-password" className="input" type={visible ? 'text' : 'password'} value={credentials.password} readOnly />
            <button type="button" aria-label={visible ? 'Hide temporary password' : 'Show temporary password'} onClick={() => setVisible(show => !show)}>
              {visible ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
            </button>
          </div>
        </div>}
        <div className="tenant-dialog-actions">
          <button type="button" className="btn btn-secondary" onClick={copyCredentials}><Copy size={16} aria-hidden="true" /> Copy login details</button>
          <button type="button" className="btn btn-primary" onClick={onClose}>Done</button>
        </div>
        {copyStatus && <p role="status" className="text-muted text-sm">{copyStatus}</p>}
      </div>
    </Modal>
  )
}

export function TenantPortalModal({ tenant, onClose, onSaved }: {
  tenant: Tenant
  onClose: () => void
  onSaved: (credentials: TenantCredentials) => void
}) {
  const [password, setPassword] = useState('')
  const [message, setMessage] = useState('')
  const [saving, setSaving] = useState(false)
  const title = tenant.has_portal_access ? 'Reset tenant password' : 'Set up tenant login'

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!isValidTemporaryPassword(password)) {
      setMessage('Use at least 8 characters and at most 72 UTF-8 bytes.')
      return
    }

    setSaving(true)
    setMessage('')
    try {
      const { data } = await tenantApi.setPortalPassword(tenant.id, password)
      onSaved({ loginId: data.data.portal_login_id, password, linkKey: data.data.portal_link_key })
    } catch (error) {
      setMessage(getApiErrorMessage(error, 'Could not save the temporary password. Try again.'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal isOpen onClose={() => { if (!saving) onClose() }} title={title} maxWidth="460px">
      <form className="account-form" onSubmit={submit}>
        {tenant.portal_login_id && <p className="account-note">Sign-in ID <strong className="break-words">{tenant.portal_login_id}</strong></p>}
        <TemporaryPasswordField id="tenant-reset-password" value={password} onChange={value => { setPassword(value); setMessage('') }} error={message} />
        <div className="tenant-dialog-actions">
          <button type="button" className="btn btn-secondary" onClick={onClose} disabled={saving}>Cancel</button>
          <button type="submit" className="btn btn-primary" disabled={saving}>
            <KeyRound size={16} aria-hidden="true" /> {saving ? 'Saving…' : 'Set temporary password'}
          </button>
        </div>
      </form>
    </Modal>
  )
}
