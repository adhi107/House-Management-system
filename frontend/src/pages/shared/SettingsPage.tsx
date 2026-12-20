import React, { useState } from 'react'
import { useAuth } from '../../contexts/AuthContext'
import { useTheme, type ThemeMode } from '../../contexts/ThemeContext'
import { useToast } from '../../contexts/ToastContext'
import { MobilePage } from '../../components/layout/AppShell'
import { MobileHeader } from '../../components/navigation'
import { ChangePasswordForm } from '../../components/auth/ChangePasswordForm'
import { Lock, Bell, User, Moon, Sun, Monitor } from 'lucide-react'

export default function SettingsPage({ role }: { role?: 'owner' | 'tenant' | 'super_admin' }) {
  const { user } = useAuth()
  const { theme, isDark, setTheme } = useTheme()
  const { success } = useToast()

  // Notification toggles
  const [emailAlerts, setEmailAlerts] = useState(true)
  const [smsAlerts, setSmsAlerts] = useState(true)
  const [paymentReminders, setPaymentReminders] = useState(true)

  const effectiveRole = role || (user?.role as any) || 'owner'

  return (
    <MobilePage role={effectiveRole} header={<MobileHeader title="Account Settings" showBack />}>
      {/* Desktop Header */}
      <div className="module-header hidden-mobile">
        <div className="module-header-info">
          <h1 className="module-header-title">Account & Security Settings</h1>
          <p className="module-header-subtitle">
            Manage your credentials, login security, and communication preferences
          </p>
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 320px), 1fr))', gap: '1.25rem' }}>
        {/* Profile Card */}
        <div className="card" style={{ padding: '1.25rem', background: 'rgb(var(--card))' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.625rem', marginBottom: '1rem', borderBottom: '1px solid rgb(var(--border))', paddingBottom: '0.75rem' }}>
            <div style={{ width: 36, height: 36, borderRadius: 10, background: 'rgb(var(--info-light))', color: 'rgb(var(--info-foreground))', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
              <User size={18} />
            </div>
            <div>
              <h3 style={{ margin: 0, fontSize: '0.9375rem', fontWeight: 800, color: 'rgb(var(--foreground))' }}>Profile Overview</h3>
              <p style={{ margin: 0, fontSize: '0.75rem', color: 'rgb(var(--muted-foreground))' }}>Personal contact information</p>
            </div>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem', fontSize: '0.8125rem' }}>
            <div>
              <label className="input-label">Full Name</label>
              <input type="text" className="input" value={user?.full_name || ''} readOnly style={{ background: 'rgb(var(--background))' }} />
            </div>
            <div>
              <label className="input-label">Email Address</label>
              <input type="email" className="input" value={user?.email || ''} readOnly style={{ background: 'rgb(var(--background))' }} />
            </div>
            <div>
              <label className="input-label">Role</label>
              <input type="text" className="input" value={(user?.role || '').toUpperCase()} readOnly style={{ background: 'rgb(var(--background))' }} />
            </div>
          </div>
        </div>

        {/* Change Password Card */}
        <div className="card" style={{ padding: '1.25rem', background: 'rgb(var(--card))' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.625rem', marginBottom: '1rem', borderBottom: '1px solid rgb(var(--border))', paddingBottom: '0.75rem' }}>
            <div style={{ width: 36, height: 36, borderRadius: 10, background: 'rgb(var(--warning-light))', color: 'rgb(var(--warning-foreground))', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
              <Lock size={18} />
            </div>
            <div>
              <h3 style={{ margin: 0, fontSize: '0.9375rem', fontWeight: 800, color: 'rgb(var(--foreground))' }}>Security & Password</h3>
              <p style={{ margin: 0, fontSize: '0.75rem', color: 'rgb(var(--muted-foreground))' }}>Update your login password</p>
            </div>
          </div>

          <ChangePasswordForm />
        </div>

        {/* Appearance Card */}
        <div className="card" style={{ padding: '1.25rem', background: 'rgb(var(--card))' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.625rem', marginBottom: '1rem', borderBottom: '1px solid rgb(var(--border))', paddingBottom: '0.75rem' }}>
            <div style={{ width: 36, height: 36, borderRadius: 10, background: 'rgb(var(--accent))', color: 'rgb(var(--accent-foreground))', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
              {isDark ? <Moon size={18} /> : <Sun size={18} />}
            </div>
            <div>
              <h3 style={{ margin: 0, fontSize: '0.9375rem', fontWeight: 800, color: 'rgb(var(--foreground))' }}>Appearance</h3>
              <p style={{ margin: 0, fontSize: '0.75rem', color: 'rgb(var(--muted-foreground))' }}>Choose light, dark, or system theme</p>
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: '0.5rem' }} role="group" aria-label="Theme preference">
            {([
              { id: 'light', label: 'Light', icon: Sun },
              { id: 'dark', label: 'Dark', icon: Moon },
              { id: 'system', label: 'System', icon: Monitor },
            ] as const).map(({ id, label, icon: Icon }) => {
              const active = theme === id
              return (
                <button
                  key={id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => {
                    setTheme(id as ThemeMode)
                    success(`Theme set to ${label}`)
                  }}
                  className={`tab-item ${active ? 'active' : ''}`}
                  style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '0.4rem', minHeight: 42, borderRadius: 'var(--radius-sm)' }}
                >
                  <Icon size={16} aria-hidden="true" />
                  <span>{label}</span>
                </button>
              )
            })}
          </div>
        </div>

        {/* Notifications & Alert Preferences */}
        <div className="card" style={{ padding: '1.25rem', background: 'rgb(var(--card))' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.625rem', marginBottom: '1rem', borderBottom: '1px solid rgb(var(--border))', paddingBottom: '0.75rem' }}>
            <div style={{ width: 36, height: 36, borderRadius: 10, background: 'rgb(var(--success-light))', color: 'rgb(var(--success-foreground))', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
              <Bell size={18} />
            </div>
            <div>
              <h3 style={{ margin: 0, fontSize: '0.9375rem', fontWeight: 800, color: 'rgb(var(--foreground))' }}>Notifications</h3>
              <p style={{ margin: 0, fontSize: '0.75rem', color: 'rgb(var(--muted-foreground))' }}>Control delivery channels</p>
            </div>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.875rem' }}>
            <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', cursor: 'pointer', fontSize: '0.8125rem' }}>
              <div>
                <p style={{ fontWeight: 700, margin: 0, color: 'rgb(var(--foreground))' }}>Email Receipts & Invoices</p>
                <p style={{ margin: 0, fontSize: '0.6875rem', color: 'rgb(var(--muted-foreground))' }}>Receive PDF copies of monthly billing</p>
              </div>
              <input
                type="checkbox"
                checked={emailAlerts}
                onChange={(e) => {
                  setEmailAlerts(e.target.checked)
                  success('Notification preference saved')
                }}
              />
            </label>

            <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', cursor: 'pointer', fontSize: '0.8125rem' }}>
              <div>
                <p style={{ fontWeight: 700, margin: 0, color: 'rgb(var(--foreground))' }}>SMS Payment Reminders</p>
                <p style={{ margin: 0, fontSize: '0.6875rem', color: 'rgb(var(--muted-foreground))' }}>Get text alert when rent is due</p>
              </div>
              <input
                type="checkbox"
                checked={smsAlerts}
                onChange={(e) => {
                  setSmsAlerts(e.target.checked)
                  success('Notification preference saved')
                }}
              />
            </label>

            <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', cursor: 'pointer', fontSize: '0.8125rem' }}>
              <div>
                <p style={{ fontWeight: 700, margin: 0, color: 'rgb(var(--foreground))' }}>Maintenance Ticket Updates</p>
                <p style={{ margin: 0, fontSize: '0.6875rem', color: 'rgb(var(--muted-foreground))' }}>Live status alerts when issues resolve</p>
              </div>
              <input
                type="checkbox"
                checked={paymentReminders}
                onChange={(e) => {
                  setPaymentReminders(e.target.checked)
                  success('Notification preference saved')
                }}
              />
            </label>
          </div>
        </div>
      </div>
    </MobilePage>
  )
}
