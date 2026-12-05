import { useId, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, CalendarClock } from 'lucide-react'
import { getApiErrorMessage, unitApi } from '../../api/client'
import { useToast } from '../../contexts/ToastContext'
import type { MoveOutNotice, Unit } from '../../types'
import { unitSpaceLabel } from './SharingSelect'
import { formatDate, Modal } from '../ui'

export function MoveOutDates({ notice }: { notice: Partial<MoveOutNotice> }) {
  const { planned_vacate_date: plannedDate, days_until_vacate: days, available_on: availableOn } = notice
  if (!plannedDate) return null

  const isOverdue = typeof days === 'number' && days < 0
  const count = Math.abs(days ?? 0)
  const dayLabel = count === 1 ? 'day' : 'days'
  const countdown = isOverdue
    ? `Vacate date overdue by ${count} ${dayLabel}`
    : days === 0 ? 'Due to vacate today'
    : typeof days === 'number' ? `Due to vacate in ${count} ${dayLabel}`
    : 'Vacate date recorded'
  const Icon = isOverdue ? AlertTriangle : CalendarClock

  return (
    <div
      className="flex items-start gap-2 rounded-lg border p-2.5 text-sm"
      style={{
        background: isOverdue ? 'rgb(var(--warning-light))' : 'rgb(var(--primary-light))',
        borderColor: isOverdue ? 'rgb(var(--warning) / 0.28)' : 'rgb(var(--border))',
        color: isOverdue ? 'rgb(var(--warning-foreground))' : 'rgb(var(--foreground))',
      }}
    >
      <Icon size={17} className="mt-0.5 shrink-0" aria-hidden="true" />
      <div className="min-w-0">
        <p className="font-bold">{countdown}</p>
        <p className="text-xs">Vacate on {formatDate(plannedDate + 'T12:00:00')}</p>
        <p className="text-xs">
          {!isOverdue && availableOn
            ? `Expected availability ${formatDate(availableOn + 'T12:00:00')}`
            : 'Availability pending confirmed move-out'}
        </p>
      </div>
    </div>
  )
}

export function UnitMoveOutNotice({ unit, onEdit }: { unit: Unit; onEdit: () => void }) {
  const canSchedule = unit.status === 'occupied' && !!unit.tenant_id
  if (!canSchedule && !unit.booking_request_id && !unit.transfer_reserved) return null

  return (
    <div className="my-2 grid gap-2">
      {unit.booking_request_id && <Link className="btn btn-secondary btn-sm" to={`/owner/room-bookings?request=${encodeURIComponent(unit.booking_request_id)}`}>Held for booking</Link>}
      {unit.transfer_reserved && <span className="badge">Reserved for transfer</span>}
      <MoveOutDates notice={unit} />
      {canSchedule && <button type="button" className="btn btn-secondary btn-sm w-full" onClick={onEdit}>
        <CalendarClock size={16} aria-hidden="true" />
        {unit.planned_vacate_date ? 'Edit vacate date' : 'Vacate on date'}
      </button>}
    </div>
  )
}

export function MoveOutNoticeModal({ unit, onClose, onSaved }: {
  unit: Unit
  onClose: () => void
  onSaved: () => void
}) {
  const dateId = useId()
  const [date, setDate] = useState(unit.planned_vacate_date ?? '')
  const [pending, setPending] = useState<'save' | 'clear' | null>(null)
  const [errorMessage, setErrorMessage] = useState('')
  const { success } = useToast()

  const save = async (selectedDate: string | null) => {
    setPending(selectedDate ? 'save' : 'clear')
    setErrorMessage('')
    try {
      await unitApi.setMoveOutNotice(unit.id, {
        planned_vacate_date: selectedDate,
        tenant_id: unit.tenant_id,
        tenant_assignment_id: unit.tenant_assignment_id ?? undefined,
      })
      success(selectedDate ? 'Vacate date saved.' : 'Vacate date cleared.')
      onSaved()
    } catch (err) {
      setErrorMessage(getApiErrorMessage(err, 'Could not update the vacate date.'))
    } finally {
      setPending(null)
    }
  }

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (date && !pending) void save(date)
  }

  return (
    <Modal
      isOpen
      onClose={() => { if (!pending) onClose() }}
      title="Vacate on date"
      maxWidth="460px"
    >
      <form className="account-form" onSubmit={submit}>
        <p className="font-semibold">{unitSpaceLabel(unit)}{unit.tenant_name ? ` · ${unit.tenant_name}` : ''}</p>
        <div className="account-field">
          <label className="input-label" htmlFor={dateId}>Vacate on date</label>
          <input
            id={dateId}
            type="date"
            className="input"
            value={date}
            onChange={event => setDate(event.target.value)}
            aria-describedby={`${dateId}-hint`}
            disabled={!!pending}
            required
          />
          <p id={`${dateId}-hint`} className="text-muted text-sm">Use Vacate once the resident has moved out.</p>
        </div>
        {errorMessage && <p className="account-error" role="alert">{errorMessage}</p>}
        <div className="flex flex-wrap gap-2">
          <button type="submit" className="btn btn-primary" disabled={!date || !!pending}>
            {pending === 'save' ? 'Saving…' : 'Save date'}
          </button>
          {unit.planned_vacate_date && (
            <button type="button" className="btn btn-secondary" disabled={!!pending} onClick={() => void save(null)}>
              {pending === 'clear' ? 'Clearing…' : 'Clear date'}
            </button>
          )}
        </div>
      </form>
    </Modal>
  )
}
