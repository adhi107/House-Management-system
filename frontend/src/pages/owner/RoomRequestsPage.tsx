import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { CalendarDays, ClipboardList } from 'lucide-react'
import { getApiErrorMessage, tenantApi } from '../../api/client'
import { bookingAmount, bookingDate, bookingTimestamp, roomBookingsApi, type OwnerRoomRequest } from '../../api/roomBookings'
import { MobilePage } from '../../components/layout/AppShell'
import { MobileHeader } from '../../components/navigation'
import { unitSpaceLabel } from '../../components/units/SharingSelect'
import { ConfirmDialog, EmptyState, ErrorState, SkeletonCard } from '../../components/ui'
import { useToast } from '../../contexts/ToastContext'

const STATUS = { pending: 'Awaiting review', confirmed: 'Accepted', released: 'Rejected', expired: 'Hold expired', assigned: 'Tenant assigned' }

export default function RoomRequestsPage() {
  const [params, setParams] = useSearchParams()
  const requestId = params.get('request') ?? undefined
  const [page, setPage] = useState(1)
  const [rows, setRows] = useState<OwnerRoomRequest[]>([])
  const [hasNext, setHasNext] = useState(false)
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)
  const [version, setVersion] = useState(0)
  const [decision, setDecision] = useState<{ request: OwnerRoomRequest; action: 'confirm' | 'release' } | null>(null)
  const [saving, setSaving] = useState(false)
  const [assigningId, setAssigningId] = useState<string | null>(null)
  const [assignmentError, setAssignmentError] = useState<{ id: string; message: string } | null>(null)
  const { success, error } = useToast()

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setFailed(false)
    roomBookingsApi.ownerRequests(page, controller.signal, requestId).then(({ data }) => {
      setRows(data.data)
      setHasNext(data.has_next)
    }).catch(() => {
      if (!controller.signal.aborted) setFailed(true)
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false)
    })
    return () => controller.abort()
  }, [page, requestId, version])

  async function review() {
    if (!decision || saving) return
    setSaving(true)
    try {
      await roomBookingsApi.review(decision.request.id, decision.action)
      success(decision.action === 'confirm' ? 'Booking accepted' : 'Booking rejected and hold released')
      setDecision(null)
      setVersion(value => value + 1)
    } catch (err) {
      error(getApiErrorMessage(err, 'Could not update the booking.'))
      setDecision(null)
      setVersion(value => value + 1)
    } finally {
      setSaving(false)
    }
  }

  async function assignRoom(request: OwnerRoomRequest) {
    if (!request.onboarded_tenant_id || assigningId) return
    setAssigningId(request.id)
    setAssignmentError(null)
    try {
      await tenantApi.assignBookedRoom(request.onboarded_tenant_id, request.id)
      success('Booked space assigned')
      setVersion(value => value + 1)
    } catch (err) {
      setAssignmentError({ id: request.id, message: getApiErrorMessage(err, 'Could not assign the booked space.') })
    } finally {
      setAssigningId(null)
    }
  }

  return (
    <MobilePage role="owner" header={<MobileHeader title="Room bookings" showBack />}>
      <div className="module-header hidden-mobile">
        <div className="module-header-info">
          <h1 className="module-header-title">Room bookings</h1>
          <p className="module-header-subtitle">Review applicants, requested move-in dates, and room holds.</p>
        </div>
      </div>
      {requestId && <button className="btn btn-secondary mb-4" type="button" onClick={() => { setPage(1); setParams({}) }}>All bookings</button>}
      {loading ? <SkeletonCard /> : failed ? <ErrorState onRetry={() => setVersion(value => value + 1)} /> : rows.length === 0 ? (
        <EmptyState icon={<ClipboardList size={28} />} title={requestId ? 'Request unavailable' : 'No room bookings yet'} />
      ) : (
        <div className="cards-grid">
          {rows.map(request => {
            const active = request.status === 'pending' || request.status === 'confirmed'
            return (
              <article className="card grid min-w-0 content-start gap-3 p-4" key={request.id}>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <h2 className="text-base font-bold break-words">{request.full_name}</h2>
                  <span className="badge">{STATUS[request.status]}</span>
                </div>
                <div className="text-sm"><strong>{request.property_name} · {unitSpaceLabel(request)}</strong></div>
                <div className="flex min-w-0 items-center gap-2 text-sm"><CalendarDays size={16} className="shrink-0" aria-hidden="true" /> Requested move-in {bookingDate(request.move_in_date)}</div>
                <div className="text-sm">Received {bookingTimestamp(request.created_at)} IST</div>
                {active && <div className="text-sm">Held until {bookingTimestamp(request.hold_until)} IST</div>}
                {active && request.expected && <p className="text-sm">Expected availability at booking was {bookingDate(request.available_on)}. Confirm vacancy before assigning.</p>}
                <a className="text-sm font-semibold" href={`tel:${request.phone}`}>{request.phone}</a>
                {request.email && <a className="text-sm break-all" href={`mailto:${request.email}`}>{request.email}</a>}
                {(request.occupation || request.permanent_address) && <details className="text-sm"><summary>Applicant details</summary>{request.occupation && <p>{request.occupation}</p>}{request.permanent_address && <p className="break-words">{request.permanent_address}</p>}</details>}
                <dl className="grid gap-1 rounded-lg border p-2 text-sm">
                  <div className="flex flex-wrap justify-between gap-2"><dt>Monthly rent</dt><dd>{bookingAmount.format(request.monthly_rent)}</dd></div>
                  <div className="flex flex-wrap justify-between gap-2"><dt>Deposit / advance</dt><dd>{bookingAmount.format(request.security_deposit)}</dd></div>
                  <div className="flex flex-wrap justify-between gap-2"><dt>Monthly maintenance</dt><dd>{bookingAmount.format(request.maintenance_charge)}</dd></div>
                </dl>
                {request.status === 'confirmed' && request.onboarded_tenant_id && <p className="text-sm">Tenant profile saved. Room assignment pending.</p>}
                {assignmentError?.id === request.id && <p className="account-error" role="alert">{assignmentError.message}</p>}
                <div className="flex flex-wrap gap-2">
                  {request.status === 'pending' && <button className="btn btn-primary btn-sm" onClick={() => setDecision({ request, action: 'confirm' })}>Accept booking</button>}
                  {request.status === 'confirmed' && (request.onboarded_tenant_id ?
                    <button className="btn btn-primary btn-sm" disabled={!!assigningId} onClick={() => assignRoom(request)}>
                      {assigningId === request.id ? 'Assigning…' : 'Assign booked room'}
                    </button> :
                    <Link className="btn btn-primary btn-sm" to="/owner/tenants/new" state={{ bookingApplicant: { full_name: request.full_name, phone: request.phone, email: request.email, occupation: request.occupation, permanent_address: request.permanent_address }, bookingAssignment: { id: request.id, propertyId: request.property_id, unitId: request.unit_id, moveIn: request.move_in_date } }}>Create tenant profile</Link>)}
                  {request.onboarded_tenant_id && <Link className="btn btn-secondary btn-sm" to={`/owner/tenants/${request.onboarded_tenant_id}`}>Open tenant profile</Link>}
                  {active && <button className="btn btn-secondary btn-sm" disabled={!!assigningId} onClick={() => setDecision({ request, action: 'release' })}>Reject booking</button>}
                </div>
              </article>
            )
          })}
        </div>
      )}
      {!loading && !failed && (page > 1 || hasNext) && <div className="mt-4 flex items-center justify-between gap-2">
        <button className="btn btn-secondary" disabled={page === 1} onClick={() => setPage(value => value - 1)}>Previous</button>
        <span>Page {page}</span>
        <button className="btn btn-secondary" disabled={!hasNext} onClick={() => setPage(value => value + 1)}>Next</button>
      </div>}
      {decision && <ConfirmDialog
        isOpen isLoading={saving} isDestructive={decision.action === 'release'}
        title={decision.action === 'confirm' ? 'Accept room booking?' : 'Reject room booking?'}
        message={decision.action === 'confirm'
          ? `Extend the hold for ${decision.request.full_name} through their requested move-in date. You can create their tenant profile and arrange portal access after accepting.`
          : `Release ${unitSpaceLabel(decision.request)} so it can appear in the booking list again as soon as its availability allows.`}
        confirmLabel={decision.action === 'confirm' ? 'Accept booking' : 'Reject booking'}
        onConfirm={review} onClose={() => { if (!saving) setDecision(null) }}
      />}
    </MobilePage>
  )
}
