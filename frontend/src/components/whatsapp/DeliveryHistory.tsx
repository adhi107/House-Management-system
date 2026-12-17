import { useEffect, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import { whatsappApi, propertyApi, getApiErrorMessage } from '../../api/client'
import { useToast } from '../../contexts/ToastContext'

function statusBadgeClass(value?: string) {
  if (!value) return 'badge-inactive'
  const normalized = value.toLowerCase()
  if (['accepted', 'delivered', 'read', 'completed'].includes(normalized)) return 'badge-active'
  if (['queued', 'pending', 'retry', 'sent', 'sending'].includes(normalized)) return 'badge-pending'
  if (['failed', 'reconciliation_required', 'cancelled', 'expired_unknown'].includes(normalized)) return 'badge-overdue'
  return 'badge-inactive'
}

export default function DeliveryHistory({ orgId }: { orgId?: string }) {
  const [rows, setRows] = useState<any[]>([])
  const [page, setPage] = useState(1)
  const [property, setProperty] = useState('')
  const [properties, setProperties] = useState<any[]>([])
  const [hasNext, setHasNext] = useState(false)
  const [busy, setBusy] = useState(false)
  const { error } = useToast()

  async function load() {
    setBusy(true)
    try {
      const { data } = await whatsappApi.deliveries({ page, property_id: property || undefined }, orgId)
      setRows(data.data || [])
      setHasNext(Boolean(data.has_next))
    } catch (e) {
      error(getApiErrorMessage(e, 'Could not load delivery history'))
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => {
    void load()
  }, [orgId, page, property])

  useEffect(() => {
    if (!orgId) {
      propertyApi.list().then(({ data }) => setProperties(data.data || [])).catch(() => {})
    }
  }, [orgId])

  return (
    <section className="card" style={{ padding: '1rem', marginBottom: '1rem' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem', flexWrap: 'wrap', marginBottom: '0.75rem' }}>
        <div>
          <h3 style={{ margin: 0, fontSize: '0.9375rem', fontWeight: 700, color: 'rgb(var(--foreground))' }}>
            WhatsApp delivery history
          </h3>
          <p className="text-muted" style={{ margin: '0.2rem 0 0', fontSize: '0.75rem' }}>
            Queue creation, central acceptance, and provider delivery are tracked separately.
          </p>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
          {!orgId && (
            <select
              className="input"
              aria-label="Property"
              style={{ minWidth: 180, minHeight: 36 }}
              value={property}
              onChange={e => {
                setProperty(e.target.value)
                setPage(1)
              }}
            >
              <option value="">All properties</option>
              {properties.map(p => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </select>
          )}
          <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => void load()}>
            <RefreshCw size={13} aria-hidden="true" /> {busy ? 'Refreshing...' : 'Refresh'}
          </button>
        </div>
      </div>

      <div style={{ overflowX: 'auto' }}>
        <table className="table" style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.8125rem' }}>
          <thead>
            <tr style={{ borderBottom: '1px solid rgb(var(--border))', textAlign: 'left', color: 'rgb(var(--muted-foreground))', fontSize: '0.75rem' }}>
              <th style={{ padding: '0.5rem 0.625rem' }}>Event</th>
              <th style={{ padding: '0.5rem 0.625rem' }}>Queue</th>
              <th style={{ padding: '0.5rem 0.625rem' }}>Execution</th>
              <th style={{ padding: '0.5rem 0.625rem' }}>Delivery</th>
              <th style={{ padding: '0.5rem 0.625rem' }}>Details</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(row => (
              <tr key={row._id || row.id} style={{ borderBottom: '1px solid rgb(var(--border))', verticalAlign: 'top' }}>
                <td style={{ padding: '0.625rem' }}>
                  <div style={{ fontWeight: 700, color: 'rgb(var(--foreground))' }}>{row.rule_name || row.event}</div>
                  {row.central_event && row.central_event !== (row.rule_name || row.event) && (
                    <div className="text-muted" style={{ fontSize: '0.7rem' }}>
                      {row.event} → {row.central_event}
                    </div>
                  )}
                  <small className="text-muted">{row.created_at}</small>
                </td>
                <td style={{ padding: '0.625rem' }}>
                  <span className={`badge ${statusBadgeClass(row.state)}`}>{row.state}</span>
                </td>
                <td style={{ padding: '0.625rem' }}>
                  <span className={`badge ${statusBadgeClass(row.execution_status || 'Pending')}`}>
                    {row.execution_status || 'Pending'}
                  </span>
                  <div style={{ marginTop: '0.25rem' }}>
                    <small className="text-muted">Request: {row.request_status || 'Unknown'}</small>
                  </div>
                </td>
                <td style={{ padding: '0.625rem' }}>
                  <span className={`badge ${statusBadgeClass(row.delivery_status)}`}>
                    {row.delivery_status || 'Unknown'}
                  </span>
                </td>
                <td style={{ padding: '0.625rem', color: 'rgb(var(--foreground))' }}>
                  {(row.reason_detail || row.reason || row.error_code || row.tracking_status) && (
                    <div style={{ fontWeight: 600, marginBottom: '0.2rem' }}>
                      {row.reason_detail || row.reason || row.error_code || row.tracking_status}
                      {row.reason && row.reason_detail && (
                        <span className="text-muted" style={{ fontWeight: 400, marginLeft: '0.35rem', fontSize: '0.75rem' }}>
                          ({row.reason})
                        </span>
                      )}
                    </div>
                  )}
                  {row.outcome_uncertain && (
                    <p style={{ margin: '0.15rem 0', color: 'rgb(var(--warning-foreground))', fontSize: '0.75rem' }}>
                      Submission outcome uncertain; reconcile before sending again.
                    </p>
                  )}
                  {row.invalid_fields?.length > 0 && (
                    <p style={{ margin: '0.15rem 0', color: 'rgb(var(--danger-foreground))', fontSize: '0.75rem' }}>
                      Invalid fields: {row.invalid_fields.join(', ')}
                    </p>
                  )}
                  <div className="text-muted" style={{ fontSize: '0.75rem', display: 'flex', flexDirection: 'column', gap: '0.1rem' }}>
                    <span>Notification: {row._id || row.id}</span>
                    {row.rule_id && <span>Rule: {row.rule_id}</span>}
                    {row.recipient_id && <span>Recipient: {row.role || 'tenant'} · {row.recipient_id}</span>}
                    {row.request_id && <span>Request: {row.request_id}</span>}
                    {row.correlation_id && <span>Correlation: {row.correlation_id}</span>}
                    {row.callback_status && <span>Callback: {row.callback_status}</span>}
                    {row.http_status && <span>Last failure HTTP: {row.http_status}</span>}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {!rows.length && !busy && (
        <p className="text-muted" style={{ textAlign: 'center', padding: '1.25rem 0', margin: 0, fontSize: '0.8125rem' }}>
          No notifications recorded.
        </p>
      )}

      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'flex-end', gap: '0.5rem', marginTop: '0.75rem' }}>
        <button type="button" className="btn btn-secondary btn-sm" disabled={busy || page === 1} onClick={() => setPage(p => p - 1)}>
          Previous
        </button>
        <span className="text-muted" style={{ fontSize: '0.75rem' }}>Page {page}</span>
        <button type="button" className="btn btn-secondary btn-sm" disabled={busy || !hasNext} onClick={() => setPage(p => p + 1)}>
          Next
        </button>
      </div>
    </section>
  )
}
