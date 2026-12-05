import { useEffect, useState, type Dispatch, type SetStateAction } from 'react'
import * as Select from '@radix-ui/react-select'
import { BedDouble, Check, ChevronDown, DoorOpen, RefreshCw } from 'lucide-react'
import { getApiErrorMessage, propertyApi, unitApi } from '../../api/client'
import { bookingAmount } from '../../api/roomBookings'
import type { Property, Unit } from '../../types'
import { sharingLabel, unitSpaceLabel } from '../units/SharingSelect'
import './TenantAssignmentFields.css'

export interface BookingAssignment {
  id: string
  propertyId: string
  unitId: string
  moveIn: string
}

export interface AssignmentDraft {
  enabled: boolean
  propertyId: string
  unit: Unit | null
  moveIn: string
  dueDay: string
}

export function indiaToday() {
  const parts = new Intl.DateTimeFormat('en', {
    timeZone: 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit',
  }).formatToParts(new Date())
  return ['year', 'month', 'day'].map(type => parts.find(part => part.type === type)?.value).join('-')
}

export function assignmentCharges(unit: Unit) {
  return {
    monthly_rent: unit.monthly_rent,
    security_deposit: unit.security_deposit === undefined ? 0 : unit.security_deposit,
    maintenance_charge: unit.maintenance_charge === undefined ? 0 : unit.maintenance_charge,
  }
}

function details(unit: Unit) {
  const floor = unit.floor_number === 0 ? 'Ground floor' : unit.floor_number == null ? '' : `Floor ${unit.floor_number}`
  return [floor, unit.sharing_capacity ? sharingLabel(unit.sharing_capacity) : unit.unit_type].filter(Boolean).join(' · ')
}

export function TenantAssignmentFields({ draft, onChange, booking, error, saving, minimumDate }: {
  draft: AssignmentDraft
  onChange: Dispatch<SetStateAction<AssignmentDraft>>
  booking?: BookingAssignment
  error?: string
  saving: boolean
  minimumDate?: string
}) {
  const [buildings, setBuildings] = useState<Property[]>([])
  const [rooms, setRooms] = useState<Unit[]>([])
  const [loadingBuildings, setLoadingBuildings] = useState(false)
  const [loadingRooms, setLoadingRooms] = useState(false)
  const [buildingError, setBuildingError] = useState('')
  const [roomError, setRoomError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const { enabled, propertyId, unit } = draft

  useEffect(() => {
    if (!enabled) return
    let active = true
    setLoadingBuildings(true)
    setBuildingError('')
    propertyApi.list().then(({ data }) => {
      if (!active) return
      const properties = data.data ?? []
      setBuildings(properties)
      if (properties.length === 1) {
        onChange(current => current.propertyId ? current : { ...current, propertyId: properties[0].id })
      }
    }).catch(err => {
      if (active) setBuildingError(getApiErrorMessage(err, 'Could not load your buildings.'))
    }).finally(() => {
      if (active) setLoadingBuildings(false)
    })
    return () => { active = false }
  }, [enabled, onChange, refresh])

  useEffect(() => {
    if (!enabled || !propertyId) return
    let active = true
    setRooms([])
    setLoadingRooms(true)
    setRoomError('')
    unitApi.list({ property_id: propertyId, status: 'vacant' }).then(({ data }) => {
      if (!active) return
      const available = ((data.data ?? []) as Unit[]).filter(candidate =>
        candidate.property_id === propertyId && candidate.status === 'vacant' && !candidate.transfer_reserved &&
        (!candidate.booking_request_id || candidate.booking_request_id === booking?.id) &&
        Object.values(assignmentCharges(candidate)).every(value => Number.isFinite(value) && value >= 0),
      )
      setRooms(available)
      onChange(current => {
        if (current.propertyId !== propertyId) return current
        const selection = current.unit
          ? available.find(candidate => candidate.id === current.unit?.id)
          : available.find(candidate => candidate.id === booking?.unitId && candidate.booking_request_id === booking?.id)
        return { ...current, unit: selection ?? null }
      })
    }).catch(err => {
      if (!active) return
      setRoomError(getApiErrorMessage(err, 'Could not load vacant rooms for this building.'))
      onChange(current => current.propertyId === propertyId ? { ...current, unit: null } : current)
    }).finally(() => {
      if (active) setLoadingRooms(false)
    })
    return () => { active = false }
  }, [enabled, propertyId, booking?.id, booking?.unitId, onChange, refresh])

  const charges = unit ? assignmentCharges(unit) : null
  const reserved = !!booking && unit?.booking_request_id === booking.id
  const loading = loadingBuildings || loadingRooms
  const failed = buildingError || roomError
  const update = (patch: Partial<AssignmentDraft>) => onChange(current => ({ ...current, ...patch }))
  const bookingUnavailable = booking?.propertyId === propertyId && !rooms.some(candidate => candidate.booking_request_id === booking?.id)

  return (
    <section className={minimumDate ? "tenant-assign tenant-assign--transfer" : "tenant-assign card"} aria-labelledby={minimumDate ? undefined : "tenant-assign-title"}>
      {!minimumDate && <div className="tenant-assign-header">
        <span className="tenant-assign-icon"><BedDouble size={22} aria-hidden="true" /></span>
        <div>
          <h2 id="tenant-assign-title">Assign a flat, room, or bed</h2>
          <p>Choose a vacant space to assign it when you register the tenant.</p>
        </div>
        <label className="tenant-assign-toggle">
          <input type="checkbox" checked={enabled} disabled={saving} onChange={event => update({ enabled: event.target.checked })} />
          Assign now
        </label>
      </div>}
      {enabled && (
        <>
          <div className="tenant-assign-grid">
            <RoomPicker label="Building" value={propertyId} disabled={saving || loadingBuildings}
              options={buildings.map(building => ({ id: building.id, label: building.name, detail: building.address }))}
              onChange={id => { setRooms([]); update({ propertyId: id, unit: null }) }} />
            <RoomPicker label="Flat, room, or bed" value={unit?.id ?? ''} disabled={saving || !propertyId || loadingRooms}
              options={rooms.map(room => ({ id: room.id, label: unitSpaceLabel(room), detail: details(room) }))}
              onChange={id => {
                const chosen = rooms.find(room => room.id === id) ?? null
                update({ unit: chosen, ...(booking && chosen?.booking_request_id === booking.id && draft.moveIn < booking.moveIn ? { moveIn: booking.moveIn } : {}) })
              }} />
            <label className="tenant-assign-field">
              <span>{minimumDate ? "Transfer date" : "Move-in date"}</span>
              <input type="date" value={draft.moveIn} min={minimumDate ?? (reserved ? booking.moveIn : undefined)} disabled={saving}
                onChange={event => update({ moveIn: event.target.value })} />
            </label>
            <label className="tenant-assign-field">
              <span>Rent due day</span>
              <input type="number" inputMode="numeric" min={1} max={28} value={draft.dueDay} disabled={saving}
                onChange={event => update({ dueDay: event.target.value })} />
            </label>
          </div>
          {loading && <p role="status">Checking available spaces…</p>}
          {!loading && !failed && propertyId && !rooms.length && <p>No vacant spaces are available in this building.</p>}
          {!loading && !failed && bookingUnavailable && <p>The booked space is occupied or its hold has changed. Check the booking before assigning.</p>}
          {reserved && <p>Held for this booking applicant.</p>}
          {(failed || propertyId) && <div className="tenant-assign-retry">
            {failed && <p role="alert">{failed}</p>}
            <button type="button" className="btn btn-secondary btn-sm" disabled={loading || saving}
              onClick={() => { update({ unit: null }); setRefresh(value => value + 1) }}>
              <RefreshCw size={15} aria-hidden="true" /> {failed ? 'Retry' : 'Refresh spaces'}
            </button>
          </div>}
          {charges && <dl className="tenant-assign-charges">
            <div><dt>Monthly rent</dt><dd>{bookingAmount.format(charges.monthly_rent)}</dd></div>
            <div><dt>Security deposit</dt><dd>{bookingAmount.format(charges.security_deposit)}</dd></div>
            <div><dt>Monthly maintenance</dt><dd>{bookingAmount.format(charges.maintenance_charge)}</dd></div>
          </dl>}
          {error && <p className="account-error" role="alert">{error}</p>}
        </>
      )}
    </section>
  )
}

function RoomPicker({ label, value, options, onChange, disabled }: {
  label: string
  value: string
  options: { id: string; label: string; detail?: string }[]
  onChange: (id: string) => void
  disabled: boolean
}) {
  return (
    <div className="tenant-assign-field">
      <span>{label}</span>
      <Select.Root value={value} onValueChange={onChange} disabled={disabled || !options.length}>
        <Select.Trigger className="tenant-assign-select" aria-label={label}>
          <DoorOpen size={16} aria-hidden="true" />
          <span><Select.Value placeholder={`Choose ${label.toLowerCase()}`} /></span>
          <Select.Icon asChild><ChevronDown size={16} aria-hidden="true" /></Select.Icon>
        </Select.Trigger>
        <Select.Portal>
          <Select.Content className="tenant-assign-menu" position="popper" align="start" sideOffset={5} collisionPadding={10}>
            <Select.Viewport>
              {options.map(option => (
                <Select.Item key={option.id} value={option.id} className="tenant-assign-option">
                  <span>
                    <Select.ItemText>{option.label}</Select.ItemText>
                    {option.detail && <small>{option.detail}</small>}
                  </span>
                  <Select.ItemIndicator><Check size={16} aria-hidden="true" /></Select.ItemIndicator>
                </Select.Item>
              ))}
            </Select.Viewport>
          </Select.Content>
        </Select.Portal>
      </Select.Root>
    </div>
  )
}
