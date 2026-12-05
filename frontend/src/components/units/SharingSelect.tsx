import type { Unit } from '../../types'

export const PROPERTY_TYPE_OPTIONS = [
  ['apartment', 'Apartment complex'], ['independent', 'Independent house'], ['villa', 'Villa'],
  ['commercial', 'Commercial property'], ['hostel', 'Hostel'], ['pg', 'Paying guest (PG)'],
  ['co_living', 'Co-living'], ['gated', 'Gated society'], ['other', 'Other property'],
] as const

export function isSharedProperty(type?: string) {
  return type === 'hostel' || type === 'pg' || type === 'co_living'
}

export function sharingLabel(capacity: number) {
  return capacity === 1 ? 'Private room (1 bed)' : `${capacity}-sharing`
}

export function unitSpaceLabel(unit: Pick<Unit, 'unit_number' | 'room_number' | 'bed_number'>) {
  return unit.room_number && unit.bed_number ? `Room ${unit.room_number} · Bed ${unit.bed_number}` : `Flat ${unit.unit_number}`
}

export function SharingSelect({ value, onChange, label = 'Room setup', allowWhole = true }: {
  value: string
  onChange: (value: string) => void
  label?: string
  allowWhole?: boolean
}) {
  return (
    <label className="account-field">
      <span className="input-label">{label}</span>
      <select className="input" value={value} onChange={event => onChange(event.target.value)}>
        {allowWhole && <option value="">Whole unit</option>}
        {[1, 2, 3, 4, 5].map(count => <option key={count} value={count}>{sharingLabel(count)}</option>)}
      </select>
      {value && <span className="input-hint">Rent, deposit, and maintenance apply to each bed. Each bed has its own booking and tenant.</span>}
    </label>
  )
}

export function SharedRoomCounts({ units }: { units: Unit[] }) {
  const groups = new Map<string, { room: string; capacity: number; occupied: number; vacant: number; held: number }>()
  for (const unit of units) {
    if (!unit.room_group_id || !unit.room_number || !unit.sharing_capacity) continue
    const group = groups.get(unit.room_group_id) ?? { room: unit.room_number, capacity: unit.sharing_capacity, occupied: 0, vacant: 0, held: 0 }
    if (unit.status === 'occupied') group.occupied++
    if (unit.status === 'vacant') {
      if (unit.booking_request_id || unit.transfer_reserved) group.held++
      else group.vacant++
    }
    groups.set(unit.room_group_id, group)
  }
  return groups.size ? (
    <ul className="mb-3 flex flex-wrap gap-2">
      {[...groups.entries()].map(([id, room]) => (
        <li key={id} className="rounded-lg border px-2 py-1 text-xs">
          <strong>Room {room.room} · {sharingLabel(room.capacity)}</strong> · {room.occupied}/{room.capacity} occupied · {room.vacant} vacant{room.held ? ` · ${room.held} held` : ''}
        </li>
      ))}
    </ul>
  ) : null
}
