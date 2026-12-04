import { useState, type FormEvent } from 'react'
import { Save } from 'lucide-react'
import { getApiErrorMessage, tenantApi } from '../../api/client'
import type { Tenant } from '../../types'
import { Modal } from '../ui'

const FIELDS = [
  { key: 'full_name', label: 'Full name', required: true, minLength: 2, maxLength: 100 },
  { key: 'phone', label: 'Phone', type: 'tel', required: true, minLength: 10, maxLength: 15 },
  { key: 'email', label: 'Contact email', type: 'email' },
  { key: 'occupation', label: 'Occupation' },
  { key: 'emergency_contact_name', label: 'Emergency contact name' },
  { key: 'emergency_contact_phone', label: 'Emergency contact phone', type: 'tel' },
  { key: 'id_type', label: 'ID type' },
  { key: 'id_number', label: 'ID number' },
] as const
type ProfileField = typeof FIELDS[number]['key'] | 'permanent_address' | 'notes'

export function EditTenantModal({ tenant, onClose, onSaved }: {
  tenant: Tenant
  onClose: () => void
  onSaved: () => void
}) {
  const [form, setForm] = useState<Record<ProfileField, string>>({
    full_name: tenant.full_name,
    phone: tenant.phone,
    email: tenant.email ?? '',
    occupation: tenant.occupation ?? '',
    emergency_contact_name: tenant.emergency_contact_name ?? '',
    emergency_contact_phone: tenant.emergency_contact_phone ?? '',
    id_type: tenant.id_type ?? '',
    id_number: tenant.id_number ?? '',
    permanent_address: tenant.permanent_address ?? '',
    notes: tenant.notes ?? '',
  })
  const [monthlyRent, setMonthlyRent] = useState(tenant.monthly_rent?.toString() ?? '')
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')

  function setField(key: ProfileField, value: string) {
    setForm(form => ({ ...form, [key]: value }))
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (form.full_name.trim().length < 2 || form.phone.replace(/\D/g, '').length < 10) {
      setMessage('Enter a name and a valid phone number.')
      return
    }

    setSaving(true)
    setMessage('')
    try {
      const changes = Object.fromEntries((Object.keys(form) as ProfileField[])
        .filter(key => form[key].trim() !== (tenant[key] ?? ''))
        .map(key => [key, form[key].trim() || null]))
      await tenantApi.update(tenant.id, {
        ...changes,
        ...(tenant.unit_id && monthlyRent !== '' ? { monthly_rent: Number(monthlyRent) } : {}),
      })
      onSaved()
    } catch (error) {
      setMessage(getApiErrorMessage(error, 'Could not save the tenant details. Try again.'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal isOpen onClose={() => { if (!saving) onClose() }} title="Edit tenant details" maxWidth="560px">
      <form className="account-form tenant-edit-form" onSubmit={submit}>
        <div className="tenant-edit-grid">
          {FIELDS.map(field => (
            <div className="account-field" key={field.key}>
              <label htmlFor={`edit-tenant-${field.key}`} className="input-label">{field.label}</label>
              <input
                id={`edit-tenant-${field.key}`}
                className="input"
                type={'type' in field ? field.type : 'text'}
                required={'required' in field && field.required}
                minLength={'minLength' in field ? field.minLength : undefined}
                maxLength={'maxLength' in field ? field.maxLength : undefined}
                value={form[field.key]}
                onChange={event => setField(field.key, event.target.value)}
              />
            </div>
          ))}
        </div>
        {tenant.has_portal_access && <p className="text-muted text-sm">The contact email is separate from the tenant’s existing sign-in ID.</p>}

        {tenant.unit_id && (
          <div className="account-field">
            <label htmlFor="edit-tenant-rent" className="input-label">Monthly rent</label>
            <input id="edit-tenant-rent" className="input" type="number" inputMode="decimal" min={0} step="0.01" value={monthlyRent} onChange={event => setMonthlyRent(event.target.value)} />
          </div>
        )}

        {([
          ['permanent_address', 'Permanent address'],
          ['notes', 'Private landlord notes'],
        ] as const).map(([key, label]) => (
          <div className="account-field" key={key}>
            <label htmlFor={`edit-tenant-${key}`} className="input-label">{label}</label>
            <textarea id={`edit-tenant-${key}`} className="input" rows={2} value={form[key]} onChange={event => setField(key, event.target.value)} />
          </div>
        ))}
        {message && <p className="account-error" role="alert">{message}</p>}
        <div className="tenant-dialog-actions">
          <button type="button" className="btn btn-secondary" onClick={onClose} disabled={saving}>Cancel</button>
          <button type="submit" className="btn btn-primary" disabled={saving}><Save size={16} aria-hidden="true" /> {saving ? 'Saving…' : 'Save changes'}</button>
        </div>
      </form>
    </Modal>
  )
}
