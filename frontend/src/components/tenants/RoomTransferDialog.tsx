import { useState, type FormEvent } from 'react'
import { getApiErrorMessage, tenantApi } from '../../api/client'
import type { PendingRoomTransfer, Tenant } from '../../types'
import { unitSpaceLabel } from '../units/SharingSelect'
import { Modal } from '../ui'
import { assignmentCharges, indiaToday, TenantAssignmentFields, type AssignmentDraft } from './TenantAssignmentFields'

export function tenantSpaceLabel(space: Pick<Tenant, 'unit_number' | 'room_number' | 'bed_number'>) {
  if (!space.unit_number) return ''
  return unitSpaceLabel({
    unit_number: space.unit_number,
    room_number: space.room_number ?? undefined,
    bed_number: space.bed_number ?? undefined,
  })
}

export function RoomTransferDialog({ tenant, onClose, onSaved }: {
  tenant: Tenant
  onClose: () => void
  onSaved: (transfer: PendingRoomTransfer) => void
}) {
  const today = indiaToday()
  const earliest = tenant.joining_date && tenant.joining_date > today ? tenant.joining_date : today
  const [draft, setDraft] = useState<AssignmentDraft>(() => ({
    enabled: true, propertyId: tenant.property_id ?? '', unit: null,
    moveIn: earliest, dueDay: String(tenant.rent_due_day ?? 5),
  }))
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (saving) return
    if (!draft.unit || !tenant.tenant_assignment_id) {
      setError('Choose a vacant destination room or bed.')
      return
    }
    if (!draft.moveIn || draft.moveIn < earliest) {
      setError('Choose an available transfer date.')
      return
    }
    const dueDay = Number(draft.dueDay)
    if (!Number.isInteger(dueDay) || dueDay < 1 || dueDay > 28) {
      setError('Choose a rent due day from 1 to 28.')
      return
    }
    setError('')
    setSaving(true)
    try {
      const { data } = await tenantApi.transferRoom(tenant.id, {
        source_assignment_id: tenant.tenant_assignment_id,
        property_id: draft.unit.property_id,
        unit_id: draft.unit.id,
        joining_date: draft.moveIn,
        rent_due_day: dueDay,
        expected_charges: assignmentCharges(draft.unit),
      })
      onSaved(data.data)
    } catch (err) {
      setError(getApiErrorMessage(err, 'Could not change the tenant’s room.'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal isOpen onClose={() => { if (!saving) onClose() }} title="Change room" maxWidth="36rem">
      <form className="grid min-w-0 gap-4" onSubmit={submit}>
        <div className="rounded-lg border p-3 text-sm">
          <strong>Current space</strong>
          <p className="break-words">{[tenantSpaceLabel(tenant), tenant.property_name].filter(Boolean).join(' · ')}</p>
        </div>
        <TenantAssignmentFields draft={draft} onChange={setDraft} minimumDate={earliest} error={error} saving={saving} />
        <p className="text-sm text-muted">A future transfer reserves the destination. The tenant keeps their current room until the transfer runs on the selected date.</p>
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn btn-secondary" disabled={saving} onClick={onClose}>Cancel</button>
          <button type="submit" className="btn btn-primary" disabled={saving || !draft.unit}>
            {saving ? 'Saving…' : draft.moveIn > today ? 'Schedule transfer' : 'Change room now'}
          </button>
        </div>
      </form>
    </Modal>
  )
}
