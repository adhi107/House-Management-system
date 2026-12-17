import React, { useEffect, useMemo, useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import {
  AlertTriangle,
  Bell,
  Building2,
  CheckCircle2,
  Clock,
  History,
  KeyRound,
  MessageSquare,
  RefreshCw,
  Save,
  Search,
  ShieldCheck,
  Users,
  XCircle,
} from 'lucide-react'
import { superAdminApi, whatsappApi, getApiErrorMessage } from '../../api/client'
import { Organization } from '../../types'
import { MobilePage } from '../../components/layout/AppShell'
import { MobileHeader } from '../../components/navigation'
import { EmptyState, ErrorState, SkeletonCard, formatDate } from '../../components/ui'
import { useToast } from '../../contexts/ToastContext'
import DeliveryHistory from '../../components/whatsapp/DeliveryHistory'
import {
  RentNotificationFields,
  RentReminderSettings,
  readRentReminderSettings,
  toRentNotificationsPayload,
} from '../../components/whatsapp/RentNotificationFields'

type ConfigTab = 'status' | 'recipients' | 'business' | 'history'
type Option = { method: string; instructions: string }

type RegistryEntry = {
  discovered_event: string
  canonical_event?: string | null
  resolution_method?: string
  description?: string
  pinned_version?: number | string | null
  version_resolution?: string
  workflow_id?: string | null
  workflow_name?: string | null
  workflow_status?: string | null
  workflow_ready?: boolean
  available?: boolean
  compatible?: boolean
  compatibility_status?: string
  incompatible_fields?: string[]
  compatibility_errors?: string[]
  input_schema?: { properties?: Record<string, unknown>; required?: string[] }
  last_synced_at?: string | null
}

type LocalEventMeta = {
  event_name: string
  category: string
  label: string
  description: string
  execution_mode: 'scheduled' | 'immediate'
}

type ReadinessSummary = {
  integration_status: string
  status_label: string
  status_reason: string
  connection_status: string
  key_configured: boolean
  external_tenant_id?: string | null
  discovered_count: number
  compatible_count: number
  incompatible_count: number
  unsupported_count?: number
  last_synced_at?: string | null
  sync_error?: string | null
  verified: boolean
  integration_ready: boolean
  global_delivery_enabled: boolean
  live_delivery_ready: boolean
  migration_status?: string | null
  migration_warnings?: string[]
}

function statusBadgeClass(statusCode?: string | null) {
  switch (statusCode) {
    case 'ready':
    case 'compatible':
    case 'connected':
      return 'badge-active'
    case 'partially_ready':
    case 'connecting':
    case 'synchronizing':
      return 'badge-pending'
    case 'incompatible_contract':
    case 'authentication_failed':
    case 'central_platform_unavailable':
    case 'incompatible':
    case 'workflow_unavailable':
    case 'ambiguous':
      return 'badge-overdue'
    default:
      return 'badge-inactive'
  }
}

export default function WhatsAppConfigPage() {
  const { orgId: routeOrgId } = useParams<{ orgId?: string }>()
  const [searchParams, setSearchParams] = useSearchParams()
  const { success, error } = useToast()

  const initialOrgId = routeOrgId || searchParams.get('orgId') || ''
  const [organizations, setOrganizations] = useState<Organization[]>([])
  const [selectedOrgId, setSelectedOrgId] = useState(initialOrgId)
  const [loadingOrgs, setLoadingOrgs] = useState(true)
  const [orgLoadError, setOrgLoadError] = useState(false)

  const [activeTab, setActiveTab] = useState<ConfigTab>('status')
  const [loadingConfig, setLoadingConfig] = useState(false)
  const [busy, setBusy] = useState(false)
  const [syncing, setSyncing] = useState(false)

  const [orgSummary, setOrgSummary] = useState<{
    id: string
    name: string
    organization_code: string
    status?: string
    feature_whatsapp: boolean
    whatsapp_key_configured: boolean
  } | null>(null)
  const [readiness, setReadiness] = useState<ReadinessSummary | null>(null)
  const [eventRegistry, setEventRegistry] = useState<RegistryEntry[]>([])
  const [localEvents, setLocalEvents] = useState<LocalEventMeta[]>([])
  const [enabledEvents, setEnabledEvents] = useState<Record<string, boolean>>({})
  const [rentReminders, setRentReminders] = useState<RentReminderSettings>(() =>
    readRentReminderSettings(null)
  )

  const [externalTenantId, setExternalTenantId] = useState('')
  const [apiKeyInput, setApiKeyInput] = useState('')
  const [showCredentialsEditor, setShowCredentialsEditor] = useState(false)

  // Recipient consent state
  const [role, setRole] = useState<'tenant' | 'owner' | 'applicant'>('tenant')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [hasNext, setHasNext] = useState(false)
  const [recipients, setRecipients] = useState<any[]>([])
  const [consentSource, setConsentSource] = useState('')
  const [consentReference, setConsentReference] = useState('')

  // Business lookup state
  const [contactSource, setContactSource] = useState('none')
  const [options, setOptions] = useState<Option[]>([])
  const [paymentVerified, setPaymentVerified] = useState(false)
  const [paymentReference, setPaymentReference] = useState('')
  const [lookupKey, setLookupKey] = useState('')
  const [lookupConfigured, setLookupConfigured] = useState(false)
  const [lookupExpiry, setLookupExpiry] = useState('')

  async function loadOrganizations() {
    setLoadingOrgs(true)
    setOrgLoadError(false)
    try {
      const { data } = await superAdminApi.listOrganizations({ per_page: 100 })
      const list: Organization[] = data.data || []
      if (initialOrgId && !list.some(o => o.id === initialOrgId)) {
        try {
          const detail = await superAdminApi.getOrganization(initialOrgId)
          if (detail.data?.data) list.unshift(detail.data.data)
        } catch {
          // Keep fetched list.
        }
      }
      setOrganizations(list)
      if (!selectedOrgId && list.length > 0) {
        const preferred = list.find(o => o.settings?.feature_whatsapp) || list[0]
        setSelectedOrgId(preferred.id)
      }
    } catch {
      setOrgLoadError(true)
    } finally {
      setLoadingOrgs(false)
    }
  }

  useEffect(() => {
    void loadOrganizations()
  }, [])

  useEffect(() => {
    if (routeOrgId && routeOrgId !== selectedOrgId) {
      setSelectedOrgId(routeOrgId)
    }
  }, [routeOrgId])

  useEffect(() => {
    if (selectedOrgId && !routeOrgId && searchParams.get('orgId') !== selectedOrgId) {
      setSearchParams({ orgId: selectedOrgId }, { replace: true })
    }
  }, [selectedOrgId])

  async function loadOrgConfig(orgId: string) {
    setLoadingConfig(true)
    setLookupKey('')
    setApiKeyInput('')
    try {
      const [configRes, settingsRes] = await Promise.all([
        whatsappApi.configuration(orgId),
        whatsappApi.businessSettings(orgId),
      ])
      const cfg = configRes.data
      const fallbackOrg = organizations.find(o => o.id === orgId)
      const orgInfo = cfg.organization || (fallbackOrg ? {
        id: fallbackOrg.id,
        name: fallbackOrg.name,
        organization_code: fallbackOrg.organization_code,
        status: fallbackOrg.status,
        feature_whatsapp: fallbackOrg.settings?.feature_whatsapp === true,
        whatsapp_key_configured: Boolean(fallbackOrg.whatsapp_key_configured),
      } : null)
      const mapping = cfg.data || null

      setOrgSummary(orgInfo)
      setReadiness(cfg.readiness || null)
      setEventRegistry(Array.isArray(mapping?.event_registry) ? mapping.event_registry : [])
      const loadedLocal: LocalEventMeta[] = Array.isArray(cfg.local_events) ? cfg.local_events : []
      setLocalEvents(loadedLocal)
      const reminderState = readRentReminderSettings(cfg.rent_notifications)
      setRentReminders(reminderState)
      const rawEnabled: Record<string, boolean> | null = mapping?.enabled_events ?? null
      const initialEnabled: Record<string, boolean> = {}
      const rentMap: Record<string, boolean> = {
        'rent.reminder.upcoming': reminderState.upcoming.enabled,
        'rent.reminder.due_today': reminderState.due_today.enabled,
        'rent.reminder.overdue': reminderState.overdue.enabled,
        'rent.reminder.follow_up': reminderState.follow_up.enabled,
        'rent.payment.confirmed': reminderState.payment_confirmation,
      }
      for (const ev of loadedLocal) {
        if (rawEnabled && typeof rawEnabled[ev.event_name] === 'boolean') {
          initialEnabled[ev.event_name] = rawEnabled[ev.event_name]
        } else if (ev.event_name in rentMap) {
          initialEnabled[ev.event_name] = rentMap[ev.event_name]
        } else {
          initialEnabled[ev.event_name] = true
        }
      }
      setEnabledEvents(initialEnabled)
      setExternalTenantId(mapping?.external_tenant_id || orgInfo?.organization_code || '')
      setShowCredentialsEditor(!orgInfo?.whatsapp_key_configured)

      const biz = settingsRes.data.data || {}
      setContactSource(biz.public_contact_source || 'none')
      setOptions(biz.payment_options || [])
      setPaymentVerified(biz.payment_options_verified === true)
      setPaymentReference(biz.verification_reference || '')
      setLookupConfigured(Boolean(settingsRes.data.lookup_key_configured))
      setLookupExpiry(settingsRes.data.lookup_key_expires_at || '')
    } catch (e) {
      error(getApiErrorMessage(e, 'Could not load organization WhatsApp configuration'))
    } finally {
      setLoadingConfig(false)
    }
  }

  async function loadRecipients(orgId = selectedOrgId, targetRole = role, targetPage = page) {
    if (!orgId) return
    const { data } = await whatsappApi.recipients(orgId, targetRole, search, targetPage)
    setRecipients(data.data || [])
    setHasNext(Boolean(data.has_next))
  }

  useEffect(() => {
    if (selectedOrgId) {
      void loadOrgConfig(selectedOrgId)
    }
  }, [selectedOrgId])

  useEffect(() => {
    if (selectedOrgId) {
      void loadRecipients(selectedOrgId, role, page).catch(e =>
        error(getApiErrorMessage(e, 'Could not load recipients'))
      )
    }
  }, [selectedOrgId, role, page])

  async function act(work: () => Promise<unknown>, message: string) {
    setBusy(true)
    try {
      await work()
      success(message)
    } catch (e) {
      error(getApiErrorMessage(e, 'Operation failed; inspect configuration and try again'))
    } finally {
      setBusy(false)
    }
  }

  async function handleRefreshSync() {
    if (!selectedOrgId) return
    setSyncing(true)
    try {
      await whatsappApi.sync(selectedOrgId)
      await loadOrgConfig(selectedOrgId)
      await loadOrganizations()
      success('Central WhatsApp events synchronized')
    } catch (e) {
      error(getApiErrorMessage(e, 'Could not refresh central events'))
    } finally {
      setSyncing(false)
    }
  }

  async function handleToggleMaster(nextEnabled: boolean) {
    if (!selectedOrgId) return
    await act(async () => {
      await superAdminApi.updateOrganization(selectedOrgId, {
        settings: { feature_whatsapp: nextEnabled },
      })
      await loadOrgConfig(selectedOrgId)
      await loadOrganizations()
    }, nextEnabled ? 'Organization WhatsApp alerts enabled and synchronized' : 'Organization WhatsApp alerts disabled (all properties blocked)')
  }

  async function handleSaveCredentials(e: React.FormEvent) {
    e.preventDefault()
    if (!selectedOrgId || !externalTenantId.trim() || !apiKeyInput.trim()) return
    await act(async () => {
      await superAdminApi.updateOrganization(selectedOrgId, {
        settings: { feature_whatsapp: true },
        whatsapp_external_tenant_id: externalTenantId.trim(),
        whatsapp_api_key: apiKeyInput.trim(),
      })
      setApiKeyInput('')
      setShowCredentialsEditor(false)
      await loadOrgConfig(selectedOrgId)
      await loadOrganizations()
    }, 'Credentials validated and events synchronized automatically')
  }

  async function handleSaveSchedules(e: React.FormEvent) {
    e.preventDefault()
    if (!selectedOrgId) return
    const nextEnabled: Record<string, boolean> = {
      ...enabledEvents,
      'rent.reminder.upcoming': rentReminders.upcoming.enabled,
      'rent.reminder.due_today': rentReminders.due_today.enabled,
      'rent.reminder.overdue': rentReminders.overdue.enabled,
      'rent.reminder.follow_up': rentReminders.follow_up.enabled,
      'rent.payment.confirmed': rentReminders.payment_confirmation,
    }
    await act(async () => {
      await whatsappApi.saveSettings(selectedOrgId, {
        enabled_events: nextEnabled,
        rent_notifications: toRentNotificationsPayload(rentReminders),
      })
      await loadOrgConfig(selectedOrgId)
    }, 'Notification preferences saved')
  }

  async function handleToggleEvent(eventName: string, nextValue: boolean) {
    if (!selectedOrgId) return
    const nextEnabled = { ...enabledEvents, [eventName]: nextValue }
    setEnabledEvents(nextEnabled)
    const nextRent = {
      ...rentReminders,
      upcoming: eventName === 'rent.reminder.upcoming' ? { ...rentReminders.upcoming, enabled: nextValue } : rentReminders.upcoming,
      due_today: eventName === 'rent.reminder.due_today' ? { ...rentReminders.due_today, enabled: nextValue } : rentReminders.due_today,
      overdue: eventName === 'rent.reminder.overdue' ? { ...rentReminders.overdue, enabled: nextValue } : rentReminders.overdue,
      follow_up: eventName === 'rent.reminder.follow_up' ? { ...rentReminders.follow_up, enabled: nextValue } : rentReminders.follow_up,
      payment_confirmation: eventName === 'rent.payment.confirmed' ? nextValue : rentReminders.payment_confirmation,
    }
    setRentReminders(nextRent)
    await act(async () => {
      await whatsappApi.saveSettings(selectedOrgId, {
        enabled_events: nextEnabled,
        rent_notifications: toRentNotificationsPayload(nextRent),
      })
      await loadOrgConfig(selectedOrgId)
    }, `${eventName} ${nextValue ? 'enabled' : 'disabled'}`)
  }

  function editOptions(update: (current: Option[]) => Option[]) {
    setOptions(update)
    setPaymentVerified(false)
  }

  const registryByCanonical = useMemo(() => {
    const map: Record<string, RegistryEntry> = {}
    for (const entry of eventRegistry) {
      if (entry.canonical_event) {
        map[entry.canonical_event] = entry
      }
    }
    return map
  }, [eventRegistry])

  const extraCentralEvents = useMemo(
    () => eventRegistry.filter(e => !e.canonical_event || !localEvents.some(l => l.event_name === e.canonical_event)),
    [eventRegistry, localEvents]
  )

  const discoveredLocalEvents = useMemo(
    () => localEvents.filter(ev => Boolean(registryByCanonical[ev.event_name])),
    [localEvents, registryByCanonical]
  )

  const otherLocalEvents = useMemo(
    () => localEvents.filter(ev => !registryByCanonical[ev.event_name]),
    [localEvents, registryByCanonical]
  )

  if (loadingOrgs) {
    return (
      <MobilePage role="super_admin" header={<MobileHeader title="WhatsApp Integration" showBack />}>
        <SkeletonCard />
      </MobilePage>
    )
  }

  if (orgLoadError) {
    return (
      <MobilePage role="super_admin" header={<MobileHeader title="WhatsApp Integration" showBack />}>
        <ErrorState onRetry={loadOrganizations} />
      </MobilePage>
    )
  }

  return (
    <MobilePage role="super_admin" header={<MobileHeader title="WhatsApp Integration" showBack />}>
      <div className="module-header hidden-mobile">
        <div className="module-header-info">
          <h1 className="module-header-title">WhatsApp Automatic Integration</h1>
          <p className="module-header-subtitle">
            Events, schemas, and compatibility are discovered and synchronized automatically from the Centralized WhatsApp Platform. Manage credentials, schedules, consent, and delivery history per organization.
          </p>
        </div>
      </div>

      {/* Organization Selector & Master Control Bar */}
      <section className="card" style={{ padding: '1rem', marginBottom: '1rem' }}>
        <div style={{ display: 'grid', gridTemplateColumns: 'minmax(240px, 1.4fr) auto', gap: '0.875rem', alignItems: 'end' }}>
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label className="input-label" htmlFor="wa-org-select">Organization</label>
            <select
              id="wa-org-select"
              className="input"
              value={selectedOrgId}
              onChange={e => setSelectedOrgId(e.target.value)}
            >
              {organizations.length === 0 && <option value="">No organizations available</option>}
              {organizations.map(org => (
                <option key={org.id} value={org.id}>
                  {org.name} ({org.organization_code}) {org.settings?.feature_whatsapp ? '· Enabled' : '· Disabled'}
                </option>
              ))}
            </select>
          </div>

          {orgSummary && (
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
              {readiness && !readiness.global_delivery_enabled && (
                <span className="badge badge-pending">
                  <AlertTriangle size={12} aria-hidden="true" /> Global Delivery Paused
                </span>
              )}
              <span className={`badge ${orgSummary.feature_whatsapp ? 'badge-active' : 'badge-inactive'}`}>
                {orgSummary.feature_whatsapp ? 'WhatsApp Enabled' : 'WhatsApp Disabled'}
              </span>
              {readiness && (
                <span className={`badge ${statusBadgeClass(readiness.integration_status)}`}>
                  {readiness.integration_ready ? <CheckCircle2 size={12} aria-hidden="true" /> : <Clock size={12} aria-hidden="true" />}
                  {readiness.status_label}
                </span>
              )}
              <button
                type="button"
                className={`btn btn-sm ${orgSummary.feature_whatsapp ? 'btn-secondary' : 'btn-primary'}`}
                disabled={busy || (!orgSummary.feature_whatsapp && !orgSummary.whatsapp_key_configured)}
                onClick={() => void handleToggleMaster(!orgSummary.feature_whatsapp)}
              >
                {orgSummary.feature_whatsapp ? 'Disable Org Alerts' : 'Enable Org Alerts'}
              </button>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setShowCredentialsEditor(v => !v)}
              >
                <KeyRound size={14} aria-hidden="true" /> {showCredentialsEditor ? 'Hide Credentials' : 'Credentials'}
              </button>
            </div>
          )}
        </div>

        {showCredentialsEditor && selectedOrgId && (
          <form
            onSubmit={handleSaveCredentials}
            style={{
              marginTop: '0.75rem',
              padding: '0.875rem',
              borderRadius: 'var(--radius-md)',
              background: 'rgb(var(--background))',
              border: '1px solid rgb(var(--border))',
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
              gap: '0.75rem',
              alignItems: 'end',
            }}
          >
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="input-label" htmlFor="wa-external-id">External Tenant ID *</label>
              <input
                id="wa-external-id"
                className="input"
                maxLength={100}
                required
                value={externalTenantId}
                onChange={e => setExternalTenantId(e.target.value)}
              />
            </div>
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="input-label" htmlFor="wa-api-key">WhatsApp API Key *</label>
              <input
                id="wa-api-key"
                type="password"
                className="input"
                autoComplete="new-password"
                spellCheck={false}
                maxLength={512}
                required
                placeholder={orgSummary?.whatsapp_key_configured ? 'Enter new key to rotate or change ID' : 'Enter WhatsApp API key'}
                value={apiKeyInput}
                onChange={e => setApiKeyInput(e.target.value)}
              />
            </div>
            <button
              type="submit"
              className="btn btn-primary"
              disabled={busy || !externalTenantId.trim() || !apiKeyInput.trim()}
            >
              <ShieldCheck size={15} aria-hidden="true" /> Validate &amp; Sync
            </button>
          </form>
        )}
      </section>

      {!selectedOrgId ? (
        <EmptyState
          icon={<Building2 size={32} />}
          title="No organization selected"
          description="Select an organization above to inspect its WhatsApp integration."
        />
      ) : loadingConfig ? (
        <SkeletonCard />
      ) : (
        <>
          <div className="tabs-scroll" role="tablist" aria-label="WhatsApp integration sections">
            {[
              { id: 'status', label: 'Discovery & Status', icon: Bell },
              { id: 'recipients', label: 'Recipient Consent', icon: Users },
              { id: 'business', label: 'Business Lookup & Access', icon: KeyRound },
              { id: 'history', label: 'Delivery History', icon: History },
            ].map(tab => {
              const Icon = tab.icon
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={activeTab === tab.id}
                  className={`tab-item ${activeTab === tab.id ? 'active' : ''}`}
                  style={{ gap: '0.4rem' }}
                  onClick={() => setActiveTab(tab.id as ConfigTab)}
                >
                  <Icon size={14} aria-hidden="true" />
                  {tab.label}
                </button>
              )
            })}
          </div>

          {activeTab === 'status' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
              {!orgSummary?.feature_whatsapp && (
                <div
                  className="card"
                  style={{
                    padding: '0.875rem 1rem',
                    background: 'rgb(var(--warning-light))',
                    borderColor: 'rgb(var(--warning) / 0.4)',
                    color: 'rgb(var(--warning-foreground))',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '0.625rem',
                    fontSize: '0.8125rem',
                  }}
                >
                  <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0 }} />
                  <span>
                    <strong>Organization WhatsApp Alerts are disabled.</strong> All properties and recipients under this organization are blocked from new WhatsApp submissions. Credentials, schedules, and consent records are preserved.
                  </span>
                </div>
              )}

              {/* Read-only Automatic Integration Status Panel */}
              <section className="card" style={{ padding: '1rem' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem', flexWrap: 'wrap', marginBottom: '0.875rem' }}>
                  <div>
                    <h3 style={{ margin: 0, fontSize: '0.9375rem', fontWeight: 700, color: 'rgb(var(--foreground))' }}>
                      Automatic Integration &amp; Discovery Status
                    </h3>
                    <p className="text-muted" style={{ margin: '0.2rem 0 0', fontSize: '0.75rem' }}>
                      {readiness?.status_reason || 'Central event contracts are synchronized automatically every 5 minutes and on credential changes.'}
                    </p>
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={busy || syncing || !orgSummary?.whatsapp_key_configured || !orgSummary?.feature_whatsapp}
                    onClick={() => void handleRefreshSync()}
                  >
                    <RefreshCw size={13} aria-hidden="true" /> {syncing ? 'Refreshing...' : 'Refresh Events'}
                  </button>
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '0.625rem' }}>
                  <div style={{ padding: '0.625rem 0.75rem', borderRadius: 'var(--radius-sm)', background: 'rgb(var(--background))', border: '1px solid rgb(var(--border))' }}>
                    <span className="text-muted" style={{ fontSize: '0.6875rem', display: 'block' }}>External Tenant ID</span>
                    <strong style={{ fontSize: '0.8125rem' }}>{readiness?.external_tenant_id || externalTenantId || '—'}</strong>
                  </div>
                  <div style={{ padding: '0.625rem 0.75rem', borderRadius: 'var(--radius-sm)', background: 'rgb(var(--background))', border: '1px solid rgb(var(--border))' }}>
                    <span className="text-muted" style={{ fontSize: '0.6875rem', display: 'block' }}>API Key &amp; Connection</span>
                    <strong style={{ fontSize: '0.8125rem' }}>
                      {readiness?.key_configured ? 'Configured' : 'Missing'} · {readiness?.connection_status || 'unknown'}
                    </strong>
                  </div>
                  <div style={{ padding: '0.625rem 0.75rem', borderRadius: 'var(--radius-sm)', background: 'rgb(var(--background))', border: '1px solid rgb(var(--border))' }}>
                    <span className="text-muted" style={{ fontSize: '0.6875rem', display: 'block' }}>Discovered Events</span>
                    <strong style={{ fontSize: '0.8125rem' }}>{readiness?.discovered_count ?? 0}</strong>
                  </div>
                  <div style={{ padding: '0.625rem 0.75rem', borderRadius: 'var(--radius-sm)', background: 'rgb(var(--background))', border: '1px solid rgb(var(--border))' }}>
                    <span className="text-muted" style={{ fontSize: '0.6875rem', display: 'block' }}>Compatible / Incompatible</span>
                    <strong style={{ fontSize: '0.8125rem' }}>
                      <span style={{ color: '#059669' }}>{readiness?.compatible_count ?? 0} compatible</span>
                      {' · '}
                      <span style={{ color: (readiness?.incompatible_count ?? 0) > 0 ? '#E11D48' : 'inherit' }}>
                        {readiness?.incompatible_count ?? 0} incompatible
                      </span>
                    </strong>
                  </div>
                  <div style={{ padding: '0.625rem 0.75rem', borderRadius: 'var(--radius-sm)', background: 'rgb(var(--background))', border: '1px solid rgb(var(--border))' }}>
                    <span className="text-muted" style={{ fontSize: '0.6875rem', display: 'block' }}>Last Synchronized</span>
                    <strong style={{ fontSize: '0.8125rem' }}>
                      {readiness?.last_synced_at ? formatDate(readiness.last_synced_at) : 'Not synced yet'}
                    </strong>
                  </div>
                  <div style={{ padding: '0.625rem 0.75rem', borderRadius: 'var(--radius-sm)', background: 'rgb(var(--background))', border: '1px solid rgb(var(--border))' }}>
                    <span className="text-muted" style={{ fontSize: '0.6875rem', display: 'block' }}>Live Delivery Switch</span>
                    <strong style={{ fontSize: '0.8125rem' }}>
                      {readiness?.live_delivery_ready
                        ? 'Live Delivery Active'
                        : readiness?.global_delivery_enabled
                          ? 'Not Ready (See Status)'
                          : 'Paused (WHATSAPP_DELIVERY_ENABLED=false)'}
                    </strong>
                  </div>
                </div>

                {readiness?.sync_error && (
                  <p style={{ margin: '0.75rem 0 0', fontSize: '0.75rem', color: 'rgb(var(--danger-foreground))' }}>
                    Last sync error: {readiness.sync_error}
                  </p>
                )}

                {readiness?.migration_warnings && readiness.migration_warnings.length > 0 && (
                  <div style={{ marginTop: '0.75rem', padding: '0.625rem 0.75rem', borderRadius: 'var(--radius-sm)', background: 'rgb(var(--warning-light))', fontSize: '0.75rem' }}>
                    <strong>Migration notice:</strong>
                    <ul style={{ margin: '0.25rem 0 0 1.25rem', padding: 0 }}>
                      {readiness.migration_warnings.map((w, idx) => <li key={idx}>{w}</li>)}
                    </ul>
                  </div>
                )}
              </section>

              {/* Automatically Discovered & Supported Notification Events */}
              <section className="card" style={{ padding: '1rem' }}>
                <h3 style={{ margin: '0 0 0.25rem', fontSize: '0.9375rem', fontWeight: 700, color: 'rgb(var(--foreground))' }}>
                  Discovered Supported Events ({discoveredLocalEvents.length})
                </h3>
                <p className="text-muted" style={{ margin: '0 0 0.75rem', fontSize: '0.75rem' }}>
                  Events below are discovered automatically from the Centralized WhatsApp Platform and resolved by canonical event ID with dynamic business payload support. Use the toggle on each event to enable or pause delivery for this organization.
                </p>

                {discoveredLocalEvents.length === 0 ? (
                  <p className="text-muted" style={{ margin: 0, fontSize: '0.8125rem' }}>
                    No supported central events discovered yet for this organization. Click Refresh Events above if central workflows were recently published.
                  </p>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                    {discoveredLocalEvents.map(ev => {
                      const entry = registryByCanonical[ev.event_name]
                      const isCompat = Boolean(entry?.compatible && entry?.available)
                      const isEnabled = enabledEvents[ev.event_name] !== false
                      const schemaFields = Object.keys(entry?.input_schema?.properties || {})
                      return (
                        <div
                          key={ev.event_name}
                          style={{
                            padding: '0.625rem 0.75rem',
                            borderRadius: 'var(--radius-sm)',
                            background: 'rgb(var(--background))',
                            border: '1px solid rgb(var(--border))',
                            display: 'flex',
                            justifyContent: 'space-between',
                            alignItems: 'center',
                            gap: '0.75rem',
                            flexWrap: 'wrap',
                          }}
                        >
                          <div style={{ flex: '1 1 300px', minWidth: 0 }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', flexWrap: 'wrap' }}>
                              <strong style={{ fontSize: '0.8125rem', color: 'rgb(var(--foreground))' }}>
                                {ev.label}
                              </strong>
                              <code style={{ fontSize: '0.7rem' }}>{ev.event_name}</code>
                              <span className="badge badge-inactive" style={{ fontSize: '0.65rem' }}>
                                {ev.execution_mode === 'scheduled' ? 'Scheduled' : 'Immediate'}
                              </span>
                            </div>
                            <p className="text-muted" style={{ margin: '0.2rem 0 0', fontSize: '0.75rem' }}>
                              {ev.description}
                              {entry?.workflow_name ? ` · Workflow: ${entry.workflow_name}` : ''}
                              {schemaFields.length > 0 ? ` · Fields: ${schemaFields.join(', ')}` : ''}
                            </p>
                            {entry?.compatibility_errors && entry.compatibility_errors.length > 0 && (
                              <p style={{ margin: '0.25rem 0 0', fontSize: '0.75rem', color: 'rgb(var(--danger-foreground))' }}>
                                {entry.compatibility_errors.join(' ')}
                              </p>
                            )}
                          </div>

                          <div style={{ display: 'flex', alignItems: 'center', gap: '0.625rem', flexShrink: 0 }}>
                            <span className={`badge ${isCompat ? 'badge-active' : 'badge-overdue'}`}>
                              {isCompat ? <CheckCircle2 size={12} aria-hidden="true" /> : <XCircle size={12} aria-hidden="true" />}
                              {isCompat ? 'Compatible & Ready' : (entry?.compatibility_status || 'Incompatible')}
                            </span>
                            <label
                              style={{
                                display: 'inline-flex',
                                alignItems: 'center',
                                gap: '0.35rem',
                                fontSize: '0.75rem',
                                fontWeight: 600,
                                cursor: busy ? 'not-allowed' : 'pointer',
                                color: 'rgb(var(--foreground))',
                              }}
                            >
                              <input
                                type="checkbox"
                                checked={isEnabled}
                                disabled={busy || !isCompat}
                                onChange={e => void handleToggleEvent(ev.event_name, e.target.checked)}
                              />
                              {isEnabled ? 'Enabled' : 'Disabled'}
                            </label>
                          </div>
                        </div>
                      )
                    })}
                  </div>
                )}

                {otherLocalEvents.length > 0 && (
                  <details style={{ marginTop: '0.875rem', paddingTop: '0.75rem', borderTop: '1px solid rgb(var(--border))' }}>
                    <summary style={{ cursor: 'pointer', fontSize: '0.8125rem', fontWeight: 600, color: 'rgb(var(--muted-foreground))' }}>
                      Other HousingApp Supported Events ({otherLocalEvents.length} not enabled centrally for this tenant)
                    </summary>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem', marginTop: '0.625rem' }}>
                      {otherLocalEvents.map(ev => (
                        <div
                          key={ev.event_name}
                          style={{
                            padding: '0.5rem 0.75rem',
                            borderRadius: 'var(--radius-sm)',
                            background: 'rgb(var(--background))',
                            border: '1px solid rgb(var(--border))',
                            display: 'flex',
                            justifyContent: 'space-between',
                            alignItems: 'center',
                            gap: '0.5rem',
                            flexWrap: 'wrap',
                          }}
                        >
                          <div>
                            <strong style={{ fontSize: '0.8rem', color: 'rgb(var(--foreground))' }}>{ev.label}</strong>{' '}
                            <code style={{ fontSize: '0.7rem' }}>{ev.event_name}</code>
                            <p className="text-muted" style={{ margin: '0.15rem 0 0', fontSize: '0.725rem' }}>{ev.description}</p>
                          </div>
                          <span className="badge badge-inactive">Not enabled centrally</span>
                        </div>
                      ))}
                    </div>
                  </details>
                )}

                {extraCentralEvents.length > 0 && (
                  <div style={{ marginTop: '1rem', paddingTop: '0.75rem', borderTop: '1px solid rgb(var(--border))' }}>
                    <h4 style={{ margin: '0 0 0.5rem', fontSize: '0.8125rem', fontWeight: 700, color: 'rgb(var(--foreground))' }}>
                      Unresolved or Unsupported Central Events ({extraCentralEvents.length})
                    </h4>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem' }}>
                      {extraCentralEvents.map(ev => (
                        <div
                          key={ev.discovered_event}
                          style={{
                            padding: '0.5rem 0.75rem',
                            borderRadius: 'var(--radius-sm)',
                            background: 'rgb(var(--background))',
                            border: '1px solid rgb(var(--border))',
                            fontSize: '0.75rem',
                          }}
                        >
                          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '0.5rem', flexWrap: 'wrap' }}>
                            <code>{ev.discovered_event}</code>
                            <span className={`badge ${statusBadgeClass(ev.compatibility_status)}`}>
                              {ev.compatibility_status || 'unsupported'}
                            </span>
                          </div>
                          {ev.compatibility_errors && ev.compatibility_errors.length > 0 && (
                            <p className="text-muted" style={{ margin: '0.2rem 0 0' }}>
                              {ev.compatibility_errors.join(' ')}
                            </p>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </section>

              {/* Notification Scheduling Preferences */}
              <section className="card" style={{ padding: '1rem' }}>
                <form onSubmit={handleSaveSchedules} style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
                  <RentNotificationFields value={rentReminders} onChange={setRentReminders} idPrefix="config-whatsapp" />
                  <div>
                    <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
                      <Save size={13} aria-hidden="true" /> Save Scheduling Preferences
                    </button>
                  </div>
                </form>
              </section>
            </div>
          )}

          {/* TAB 2: Recipient Consent */}
          {activeTab === 'recipients' && (
            <section className="card" style={{ padding: '1rem' }}>
              <h3 style={{ margin: '0 0 0.25rem', fontSize: '0.9375rem', fontWeight: 700, color: 'rgb(var(--foreground))' }}>
                Recipient consent
              </h3>
              <p className="text-muted" style={{ margin: '0 0 0.75rem', fontSize: '0.75rem' }}>
                Record explicit opt-in permission and evidence source. A phone number alone does not establish WhatsApp consent.
              </p>

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '0.5rem', marginBottom: '0.75rem' }}>
                <select
                  className="input"
                  aria-label="Recipient type"
                  value={role}
                  onChange={e => {
                    setRole(e.target.value as 'tenant' | 'owner' | 'applicant')
                    setPage(1)
                  }}
                >
                  <option value="tenant">Tenants</option>
                  <option value="owner">Owners</option>
                  <option value="applicant">Applicants</option>
                </select>
                <input
                  className="input"
                  aria-label="Search recipient name"
                  value={search}
                  onChange={e => setSearch(e.target.value)}
                  placeholder="Search recipient name"
                />
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={busy}
                  onClick={() => {
                    setPage(1)
                    void act(() => loadRecipients(selectedOrgId, role, 1), 'Recipients refreshed')
                  }}
                >
                  <Search size={14} aria-hidden="true" /> Search
                </button>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '0.5rem', marginBottom: '0.875rem' }}>
                <label className="input-label">
                  Consent source
                  <input
                    className="input"
                    value={consentSource}
                    maxLength={100}
                    onChange={e => setConsentSource(e.target.value)}
                    placeholder="How permission was obtained"
                  />
                </label>
                <label className="input-label">
                  Consent reference
                  <input
                    className="input"
                    value={consentReference}
                    maxLength={200}
                    onChange={e => setConsentReference(e.target.value)}
                    placeholder="Evidence reference (no sensitive docs)"
                  />
                </label>
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                {recipients.map(person => (
                  <div
                    key={person.id}
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      gap: '0.75rem',
                      flexWrap: 'wrap',
                      padding: '0.625rem 0.75rem',
                      borderRadius: 'var(--radius-sm)',
                      background: 'rgb(var(--background))',
                      border: '1px solid rgb(var(--border))',
                    }}
                  >
                    <div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
                        <strong style={{ fontSize: '0.875rem', color: 'rgb(var(--foreground))' }}>
                          {person.full_name || 'Unnamed'}
                        </strong>
                        <span className={`badge ${person.enabled ? 'badge-active' : person.consent_status === 'phone_changed' ? 'badge-pending' : 'badge-inactive'}`}>
                          {person.enabled
                            ? 'Eligible'
                            : person.consent_status === 'phone_changed'
                              ? 'Re-consent Needed'
                              : person.consent_status === 'disabled'
                                ? 'Consent Disabled'
                                : person.consent_status === 'invalid_phone'
                                  ? 'Invalid Phone'
                                  : 'Not Opted In'}
                        </span>
                      </div>
                      <div className="text-muted" style={{ fontSize: '0.75rem', marginTop: '0.15rem' }}>
                        {person.phone || 'No phone number'}
                        {person.property_name ? ` · ${person.property_name}` : ''}
                        {person.unit_label ? ` (${person.unit_label})` : ''}
                        {person.email ? ` · ${person.email}` : ''}
                        {person.consent_source ? ` · Source: ${person.consent_source}` : ''}
                      </div>
                    </div>

                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      disabled={busy || (!person.enabled && (!consentSource.trim() || !consentReference.trim() || !person.phone))}
                      onClick={() =>
                        void act(async () => {
                          await whatsappApi.consent(selectedOrgId, role, person.id, {
                            enabled: !person.enabled,
                            phone: person.phone,
                            consent_source: consentSource || undefined,
                            consent_reference: consentReference || undefined,
                          })
                          await loadRecipients(selectedOrgId, role, page)
                        }, person.enabled ? 'Consent revoked' : 'Consent recorded for current phone')
                      }
                    >
                      {person.enabled ? 'Revoke' : 'Record consent'}
                    </button>
                  </div>
                ))}
                {recipients.length === 0 && (
                  <p className="text-muted" style={{ textAlign: 'center', padding: '1rem 0', margin: 0, fontSize: '0.8125rem' }}>
                    No recipients found for this filter.
                  </p>
                )}
              </div>

              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'flex-end', gap: '0.5rem', marginTop: '0.75rem' }}>
                <button type="button" className="btn btn-secondary btn-sm" disabled={page === 1} onClick={() => setPage(p => p - 1)}>
                  Previous
                </button>
                <span className="text-muted" style={{ fontSize: '0.75rem' }}>Page {page}</span>
                <button type="button" className="btn btn-secondary btn-sm" disabled={!hasNext} onClick={() => setPage(p => p + 1)}>
                  Next
                </button>
              </div>
            </section>
          )}

          {/* TAB 3: Business Lookup & Access */}
          {activeTab === 'business' && (
            <section className="card" style={{ padding: '1rem', display: 'flex', flexDirection: 'column', gap: '0.875rem' }}>
              <div>
                <h3 style={{ margin: '0 0 0.25rem', fontSize: '0.9375rem', fontWeight: 700, color: 'rgb(var(--foreground))' }}>
                  Business lookup access
                </h3>
                <p className="text-muted" style={{ margin: 0, fontSize: '0.75rem' }}>
                  Dedicated read-only credential for the central HTTP integration. Rotating or revoking immediately invalidates the previous lookup key.
                </p>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
                <span className={`badge ${lookupConfigured ? 'badge-active' : 'badge-inactive'}`}>
                  {lookupConfigured ? 'Lookup key active' : 'No lookup key'}
                </span>
                {lookupExpiry && (
                  <span className="text-muted" style={{ fontSize: '0.75rem' }}>
                    Expires: {formatDate(lookupExpiry)}
                  </span>
                )}
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={busy || !orgSummary?.whatsapp_key_configured}
                  onClick={() =>
                    void act(async () => {
                      const { data } = await whatsappApi.rotateLookupKey(selectedOrgId)
                      setLookupKey(data.key)
                      setLookupConfigured(true)
                      setLookupExpiry(data.expires_at)
                    }, 'Lookup key rotated; copy it securely to the central HTTP integration')
                  }
                >
                  Rotate 30-day lookup key
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={busy || !lookupConfigured}
                  onClick={() =>
                    void act(async () => {
                      await whatsappApi.revokeLookupKey(selectedOrgId)
                      setLookupKey('')
                      setLookupConfigured(false)
                      setLookupExpiry('')
                    }, 'Lookup key revoked')
                  }
                >
                  Revoke lookup key
                </button>
              </div>

              {lookupKey && (
                <div style={{
                  padding: '0.75rem',
                  borderRadius: 'var(--radius-sm)',
                  background: 'rgb(var(--background))',
                  border: '1px solid rgb(var(--border))',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '0.5rem',
                }}>
                  <label className="input-label" style={{ marginBottom: 0 }}>
                    Copy once to the central secret store
                    <input
                      className="input"
                      type="password"
                      readOnly
                      value={lookupKey}
                      onFocus={e => e.target.select()}
                    />
                  </label>
                  <div>
                    <button type="button" className="btn btn-secondary btn-sm" onClick={() => setLookupKey('')}>
                      Clear displayed key
                    </button>
                  </div>
                </div>
              )}

              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="input-label" htmlFor="wa-contact-source">Public administrator phone source</label>
                <select
                  id="wa-contact-source"
                  className="input"
                  value={contactSource}
                  onChange={e => setContactSource(e.target.value)}
                >
                  <option value="none">Do not publish</option>
                  <option value="organization">Organization contact phone</option>
                  <option value="property_booking">Property booking contact phone</option>
                </select>
              </div>

              <div style={{ borderTop: '1px solid rgb(var(--border))', paddingTop: '0.75rem' }}>
                <h4 style={{ margin: '0 0 0.25rem', fontSize: '0.875rem', fontWeight: 700, color: 'rgb(var(--foreground))' }}>
                  Verified payment instructions
                </h4>
                <p className="text-muted" style={{ margin: '0 0 0.625rem', fontSize: '0.75rem' }}>
                  Leave empty when verified collection details are unavailable. No default payee or payment link is generated.
                </p>

                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                  {options.map((option, i) => (
                    <div
                      key={i}
                      style={{
                        display: 'grid',
                        gridTemplateColumns: '150px 1fr auto',
                        gap: '0.5rem',
                        alignItems: 'start',
                      }}
                    >
                      <select
                        className="input"
                        aria-label="Payment method"
                        value={option.method}
                        onChange={e => editOptions(all => all.map((o, n) => (n === i ? { ...o, method: e.target.value } : o)))}
                      >
                        {['cash', 'upi', 'bank_transfer', 'card', 'cheque', 'other'].map(m => (
                          <option key={m} value={m}>{m}</option>
                        ))}
                      </select>
                      <textarea
                        className="input"
                        rows={2}
                        style={{ height: 'auto' }}
                        aria-label="Verified payment instructions"
                        value={option.instructions}
                        maxLength={1000}
                        onChange={e => editOptions(all => all.map((o, n) => (n === i ? { ...o, instructions: e.target.value } : o)))}
                      />
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => editOptions(all => all.filter((_, n) => n !== i))}
                      >
                        Remove
                      </button>
                    </div>
                  ))}
                </div>

                <div style={{ marginTop: '0.625rem', display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                  <div>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      disabled={options.length >= 10}
                      onClick={() => editOptions(all => [...all, { method: 'cash', instructions: '' }])}
                    >
                      Add verified option
                    </button>
                  </div>

                  <label style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontSize: '0.8125rem', color: 'rgb(var(--foreground))' }}>
                    <input
                      type="checkbox"
                      checked={paymentVerified}
                      onChange={e => setPaymentVerified(e.target.checked)}
                    />
                    I verified these collection instructions for this organization
                  </label>

                  <input
                    className="input"
                    aria-label="Payment verification reference"
                    value={paymentReference}
                    maxLength={200}
                    onChange={e => setPaymentReference(e.target.value)}
                    placeholder="Verification reference"
                  />

                  <div>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      disabled={busy || (options.length > 0 && (!paymentVerified || !paymentReference.trim()))}
                      onClick={() =>
                        void act(async () => {
                          await whatsappApi.saveBusinessSettings(selectedOrgId, {
                            public_contact_source: contactSource,
                            payment_options: options,
                            payment_options_verified: paymentVerified,
                            verification_reference: paymentReference || null,
                          })
                        }, 'Business lookup settings saved')
                      }
                    >
                      <Save size={13} aria-hidden="true" /> Save business settings
                    </button>
                  </div>
                </div>
              </div>
            </section>
          )}

          {/* TAB 4: Delivery History */}
          {activeTab === 'history' && <DeliveryHistory orgId={selectedOrgId} />}
        </>
      )}
    </MobilePage>
  )
}
