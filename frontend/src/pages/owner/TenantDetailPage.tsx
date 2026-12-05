import React, { useState, useEffect } from 'react'
import { useParams, useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowRightLeft, CreditCard, KeyRound, Link2, Pencil, Wrench } from 'lucide-react'
import { getApiErrorMessage, tenantApi, rentApi } from '../../api/client'
import { Tenant, RentInvoice } from '../../types'
import { MobilePage } from '../../components/layout/AppShell'
import { MobileHeader } from '../../components/navigation'
import { ConfirmDialog, formatCurrency, formatDate, ErrorState, SkeletonCard, StatusBadge, Avatar } from '../../components/ui'
import PaymentSheet from './PaymentSheet'
import { EditTenantModal } from '../../components/tenants/EditTenantModal'
import { TenantCredentialsDialog, TenantPortalModal, type TenantCredentials } from '../../components/tenants/TenantPortalDialogs'
import { bookingDate } from '../../api/roomBookings'
import { RoomTransferDialog, tenantSpaceLabel } from '../../components/tenants/RoomTransferDialog'
import { indiaToday } from '../../components/tenants/TenantAssignmentFields'
import { useToast } from '../../contexts/ToastContext'
import './TenantDetailPage.css'

export default function TenantDetailPage() {
  const { tenantId } = useParams<{ tenantId: string }>()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const [tenant, setTenant] = useState<Tenant | null>(null)
  const [invoices, setInvoices] = useState<RentInvoice[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState(false)
  const [payInvoice, setPayInvoice] = useState<RentInvoice | null>(null)
  const [editing, setEditing] = useState(false)
  const [showPortal, setShowPortal] = useState(false)
  const [credentials, setCredentials] = useState<TenantCredentials | null>(null)
  const { success, error: showError } = useToast()
  const [sharing, setSharing] = useState(false)
  const changingRoom = searchParams.get('action') === 'change-room'
  const [confirmCancel, setConfirmCancel] = useState(false)
  const [cancelling, setCancelling] = useState(false)

  const load = async () => {
    setError(false)
    try {
      const [tRes, invRes] = await Promise.all([
        tenantApi.get(tenantId!),
        rentApi.listInvoices({ tenant_id: tenantId }),
      ])
      setTenant(tRes.data.data)
      setInvoices(invRes.data.data || [])
    } catch {
      setError(true)
    } finally {
      setIsLoading(false)
    }
  }

  useEffect(() => { load() }, [tenantId])

  const transfer = tenant?.pending_room_transfer
  const canChangeRoom = !!tenant?.tenant_assignment_id && !transfer

  useEffect(() => {
    if (!changingRoom || !tenant || tenant.id !== tenantId || canChangeRoom) return
    const next = new URLSearchParams(searchParams)
    next.delete('action')
    setSearchParams(next, { replace: true })
  }, [changingRoom, tenant, tenantId, canChangeRoom, searchParams, setSearchParams])
  useEffect(() => {
    if (!tenantId || !transfer) return
    let active = true
    const timer = window.setInterval(() => {
      if (transfer.state === "scheduled" && transfer.effective_date > indiaToday()) return
      void tenantApi.get(tenantId).then(({ data }) => { if (active) setTenant(data.data) }).catch(() => {})
    }, 15_000)
    return () => { active = false; window.clearInterval(timer) }
  }, [tenantId, transfer?.id, transfer?.state, transfer?.effective_date])

  if (isLoading) return <MobilePage role="owner" header={<MobileHeader title="Tenant" showBack />}><SkeletonCard /></MobilePage>
  if (error || !tenant) return <MobilePage role="owner" header={<MobileHeader title="Tenant" showBack />}><ErrorState onRetry={load} /></MobilePage>

  function setChangingRoom(open: boolean) {
    const next = new URLSearchParams(searchParams)
    if (open) next.set('action', 'change-room')
    else next.delete('action')
    setSearchParams(next, { replace: true })
  }

  async function shareLogin() {
    if (!tenant?.portal_login_id) return
    setSharing(true)
    try {
      const linkKey = tenant.portal_link_key || (await tenantApi.getOrCreatePortalLink(tenant.id)).data.data.portal_link_key
      setCredentials({ loginId: tenant.portal_login_id, linkKey })
    } catch (error) {
      showError(getApiErrorMessage(error, 'Could not prepare the sign-in link.'))
    } finally {
      setSharing(false)
    }
  }

  async function cancelScheduledTransfer() {
    if (!tenant || !transfer || cancelling) return
    setCancelling(true)
    try {
      await tenantApi.cancelRoomTransfer(tenant.id, transfer.id)
      setConfirmCancel(false)
      success('Room transfer cancelled')
      await load()
    } catch (err) {
      setConfirmCancel(false)
      showError(getApiErrorMessage(err, 'Could not cancel the transfer.'))
      await load()
    } finally {
      setCancelling(false)
    }
  }

  const pendingInvoice = invoices.find((i) => i.status !== 'paid' && i.status !== 'waived')

  return (
    <MobilePage role="owner" header={<MobileHeader title="Tenant Details" showBack />}>
      <div className="tenant-details">
        <div className="tenant-details-stack">
          <section className="card tenant-details-card tenant-details-profile" aria-labelledby="tenant-name">
            <Avatar name={tenant.full_name} src={tenant.profile_photo} size="lg" />
            <div className="tenant-details-identity">
              <h2 id="tenant-name">{tenant.full_name}</h2>
              {tenant.unit_number && <p>{[tenantSpaceLabel(tenant), tenant.property_name].filter(Boolean).join(' · ')}</p>}
              {tenant.phone && <a href={`tel:${tenant.phone}`}>{tenant.phone}</a>}
            </div>
            <button type="button" className="btn btn-secondary tenant-details-edit" onClick={() => setEditing(true)}>
              <Pencil size={17} aria-hidden="true" /> Edit details
            </button>
          </section>

          {(tenant.tenant_assignment_id || transfer) && (
            <section className="card tenant-details-card tenant-details-assignment" aria-labelledby="room-transfer-heading">
              <div className="tenant-details-section-row">
                <h3 id="room-transfer-heading">Room assignment</h3>
                {canChangeRoom && (
                  <button type="button" className="btn btn-secondary" onClick={() => setChangingRoom(true)}>
                    <ArrowRightLeft size={16} aria-hidden="true" /> Change room
                  </button>
                )}
              </div>
              {transfer && (
                <div className="tenant-details-transfer">
                  <div className="tenant-details-transfer-text">
                    <p><strong>{transfer.state === 'scheduled' ? 'Scheduled transfer' : 'Transfer processing'}</strong></p>
                    <p>{tenantSpaceLabel(transfer)} · {transfer.property_name}</p>
                    <p className="tenant-details-muted">{bookingDate(transfer.effective_date)}</p>
                  </div>
                  {transfer.state === 'scheduled' && <button type="button" className="btn btn-secondary" onClick={() => setConfirmCancel(true)}>Cancel transfer</button>}
                </div>
              )}
            </section>
          )}

          <div className="tenant-details-columns">
            <section className="card tenant-details-card tenant-details-info" aria-labelledby="tenant-info-heading">
              <h3 id="tenant-info-heading">Resident information</h3>
              <dl>
                <InfoRow label="Monthly rent" value={tenant.monthly_rent != null ? formatCurrency(tenant.monthly_rent) : '—'} />
                <InfoRow label="Rent due day" value={tenant.rent_due_day ? `Day ${tenant.rent_due_day} of each month` : '—'} />
                <InfoRow label="Joining date" value={tenant.joining_date ? formatDate(tenant.joining_date) : '—'} />
                <InfoRow multiline label="Email" value={tenant.email || '—'} />
                <InfoRow multiline label="Occupation" value={tenant.occupation || '—'} />
                <InfoRow multiline label="Permanent address" value={tenant.permanent_address || '—'} />
                <InfoRow multiline label="Emergency contact" value={[tenant.emergency_contact_name, tenant.emergency_contact_phone].filter(Boolean).join(' · ') || '—'} />
                <InfoRow label="ID" value={[tenant.id_type, tenant.id_number].filter(Boolean).join(' · ') || '—'} />
                {tenant.notes && <InfoRow multiline label="Private notes" value={tenant.notes} />}
              </dl>
            </section>

            <div className="tenant-details-side">
              <section className="card tenant-details-card tenant-details-login" aria-labelledby="tenant-login-heading">
                <div>
                  <h3 id="tenant-login-heading">Tenant login</h3>
                  {tenant.portal_login_id ? (
                    <p className="tenant-details-muted">Sign-in ID <strong>{tenant.portal_login_id}</strong></p>
                  ) : (
                    <p className="tenant-details-muted">Portal access can be set up with a temporary password.</p>
                  )}
                </div>
                <div className="tenant-details-buttons">
                  {tenant.portal_login_id && (
                    <button type="button" className="btn btn-secondary" onClick={shareLogin} disabled={sharing}>
                      <Link2 size={17} aria-hidden="true" /> Share sign-in link
                    </button>
                  )}
                  <button type="button" className="btn btn-secondary" onClick={() => setShowPortal(true)}>
                    <KeyRound size={17} aria-hidden="true" />
                    {tenant.has_portal_access ? 'Reset password' : 'Set up login'}
                  </button>
                </div>
              </section>

              <div className="tenant-details-buttons" role="group" aria-label="Resident actions">
                {pendingInvoice && (
                  <button type="button" className="btn btn-primary" onClick={() => setPayInvoice(pendingInvoice)}>
                    <CreditCard size={16} aria-hidden="true" /> Record payment
                  </button>
                )}
                <button type="button" className="btn btn-secondary" onClick={() => navigate(`/owner/maintenance?tenant_id=${tenantId}`)}>
                  <Wrench size={16} aria-hidden="true" /> Maintenance
                </button>
              </div>
            </div>
          </div>

          <section className="tenant-details-rent" aria-labelledby="tenant-rent-heading">
            <h3 id="tenant-rent-heading">Rent history</h3>
            {invoices.map(inv => (
              <div key={inv.id} className="card tenant-details-card tenant-details-invoice"
                style={{ borderInlineStartColor: `rgb(var(--${inv.status === 'paid' ? 'success' : inv.status === 'overdue' ? 'danger' : 'warning'}))` }}>
                <div>
                  <p><strong>{new Date(inv.billing_month + '-01').toLocaleDateString('en-IN', { month: 'long', year: 'numeric' })}</strong></p>
                  <p className="tenant-details-muted">Due {formatDate(inv.due_date)}</p>
                </div>
                <div className="tenant-details-invoice-amount">
                  <p><strong>{formatCurrency(inv.total_amount)}</strong></p>
                  <StatusBadge status={inv.status} />
                </div>
              </div>
            ))}
            {invoices.length === 0 && <p className="card tenant-details-card tenant-details-muted">No rent history yet</p>}
          </section>
        </div>
      </div>

      <div className="tenant-details-dialogs">
        {changingRoom && canChangeRoom && tenant.id === tenantId && <RoomTransferDialog tenant={tenant} onClose={() => setChangingRoom(false)} onSaved={result => {
          setChangingRoom(false)
          success(result.state === 'completed' ? 'Tenant moved to the new room' : 'Room transfer scheduled')
          void load()
        }} />}
        {confirmCancel && transfer && <ConfirmDialog isOpen isLoading={cancelling} isDestructive
          title="Cancel this room transfer?" message="The destination will be available for booking again."
          confirmLabel="Cancel transfer" onConfirm={cancelScheduledTransfer} onClose={() => { if (!cancelling) setConfirmCancel(false) }} />}

        {editing && (
          <EditTenantModal tenant={tenant} onClose={() => setEditing(false)} onSaved={() => {
            setEditing(false)
            success('Tenant details saved')
            void load()
          }} />
        )}
        {showPortal && (
          <TenantPortalModal tenant={tenant} onClose={() => setShowPortal(false)} onSaved={value => {
            setShowPortal(false)
            setCredentials(value)
            void load()
          }} />
        )}
        {credentials && <TenantCredentialsDialog credentials={credentials} onClose={() => setCredentials(null)} />}

        {payInvoice && (
          <PaymentSheet invoice={payInvoice} onClose={() => setPayInvoice(null)} onSuccess={() => { setPayInvoice(null); load() }} />
        )}
      </div>
    </MobilePage>
  )
}

function InfoRow({ label, value, multiline }: { label: string; value: string; multiline?: boolean }) {
  return (
    <div className={multiline && value !== "—" ? "tenant-details-info-row tenant-details-info-row--multiline" : "tenant-details-info-row"}>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  )
}
