import React, { useState, useEffect } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  Plus,
  TrendingUp,
  TrendingDown,
  Building2,
  Users,
  Home,
  AlertTriangle,
  ChevronRight,
  RefreshCw,
  Sparkles,
  Zap,
  CreditCard,
  Wrench,
  FilePlus,
  IndianRupee,
  BarChart3,
  CheckCircle2,
  ArrowUpRight,
  Clock,
  Send,
  Megaphone,
  FileText,
  ShieldCheck,
  ReceiptIndianRupee,
  Layers,
  ArrowRight,
  CalendarClock,
} from 'lucide-react'
import { useAuth } from '../../contexts/AuthContext'
import { bookingDate } from '../../api/roomBookings'
import { dashboardApi, propertyApi } from '../../api/client'
import { DashboardSummary, Property } from '../../types'
import { BuildingFilter } from '../../components/properties/BuildingFilter'
import { unitSpaceLabel } from '../../components/units/SharingSelect'
import { MoveOutDates } from '../../components/units/MoveOutNotice'
import { MobilePage } from '../../components/layout/AppShell'
import { formatCurrency, SkeletonKpi, EmptyState, ErrorState, StatusBadge, ProgressBar } from '../../components/ui'
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Legend,
} from 'recharts'

export default function OwnerDashboardPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const [summary, setSummary] = useState<DashboardSummary | null>(null)
  const [properties, setProperties] = useState<Property[]>([])
  const [selectedProp, setSelectedProp] = useState<string>('')
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState(false)

  const now = new Date()
  const upcomingRooms = summary?.upcoming_available_rooms ?? []

  const load = async () => {
    setIsLoading(true)
    setError(false)
    try {
      const [sumRes, propRes] = await Promise.all([
        dashboardApi.getSummary(selectedProp || undefined),
        propertyApi.list(),
      ])
      setSummary(sumRes.data.data)
      setProperties(propRes.data.data || [])
    } catch {
      setError(true)
    } finally {
      setIsLoading(false)
    }
  }

  useEffect(() => {
    load()
  }, [selectedProp])

  return (
    <MobilePage
      role="owner"
      header={
        <nav className="mobile-only mobile-shortcuts dashboard-shortcuts" aria-label="Dashboard shortcuts">
          {[
            { to: '/owner/units', label: 'Units', icon: Home },
            { to: '/owner/tenants', label: 'Residents', icon: Users },
            { to: '/owner/payments', label: 'Payments', icon: CreditCard },
            { to: '/owner/reports', label: 'Reports', icon: BarChart3 },
          ].map(({ to, label, icon: Icon }) => (
            <Link key={to} to={to} className="mobile-shortcut">
              <Icon size={16} aria-hidden="true" />
              {label}
            </Link>
          ))}
        </nav>
      }
    >
      {/* Top Header Controls: Building Selector & Organization Breadcrumb */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          marginBottom: '1.25rem',
          width: '100%',
        }}
      >
        <div className="flex min-w-0 flex-wrap items-center gap-3">
          <div className="dashboard-building-filter">
            <BuildingFilter value={selectedProp} properties={properties} onChange={setSelectedProp} />
          </div>
          <span className="hidden-mobile text-sm font-semibold text-[rgb(var(--muted-foreground))]">
            {summary?.organization_name || user?.organization_name}
          </span>
        </div>

        {/* Desktop Quick Shortcuts */}
        <div className="hidden-mobile" style={{ display: 'flex', gap: '0.5rem' }}>
          <button
            className="btn btn-secondary btn-sm"
            onClick={() => navigate('/owner/rent/generate')}
            style={{ gap: '0.25rem' }}
          >
            <Zap size={14} aria-hidden="true" /> Generate Invoices
          </button>
          <button
            className="btn btn-secondary btn-sm"
            onClick={() => navigate('/owner/units')}
            style={{ gap: '0.25rem' }}
          >
            <Plus size={14} /> Add Flat
          </button>
          <button
            className="btn btn-primary btn-sm"
            onClick={() => navigate('/owner/properties/new')}
            style={{ gap: '0.25rem', fontWeight: 700 }}
          >
            <Plus size={14} /> New Building
          </button>
        </div>
      </div>

      {isLoading ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
          <SkeletonKpi />
          <SkeletonKpi />
        </div>
      ) : error || !summary ? (
        <ErrorState onRetry={load} />
      ) : (
        <div
          className="animate-fade-in"
          style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem', width: '100%' }}
        >
          {/* EXECUTIVE OVERVIEW: HERO FINANCIAL CARD (LEFT) + 4 METRIC TILES (RIGHT) */}
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 320px), 1fr))',
              gap: '1rem',
              alignItems: 'stretch',
            }}
          >
            {/* Left: Compact Hero Financial Card with Net Operating Income */}
            <div
              className="hero-banner"
              onClick={() => navigate('/owner/rent')}
              style={{
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'space-between',
                minHeight: 180,
                background: 'radial-gradient(ellipse at 100% 0%, rgba(182, 145, 95, 0.24), transparent 52%), linear-gradient(135deg, #14243a, #253951)',
                color: '#fffaf1',
                padding: '1.25rem 1.5rem',
                cursor: 'pointer',
                borderRadius: '1rem',
                boxShadow: '0 10px 24px rgba(20, 36, 58, 0.16)',
              }}
            >
              <div>
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    marginBottom: '0.375rem',
                    gap: '0.375rem 0.5rem',
                    flexWrap: 'wrap',
                  }}
                >
                  <span
                    style={{
                      fontSize: '0.75rem',
                      fontWeight: 800,
                      textTransform: 'uppercase',
                      letterSpacing: '0.06em',
                      opacity: 0.9,
                      display: 'flex',
                      alignItems: 'center',
                      gap: '0.375rem',
                    }}
                  >
                    <Sparkles size={14} /> Collected Rent ({now.toLocaleString('default', { month: 'short' })})
                  </span>
                  <span
                    style={{
                      background: 'rgba(240, 212, 167, 0.12)',
                      color: '#f0d4a7',
                      padding: '0.2rem 0.5rem',
                      borderRadius: '1rem',
                      fontSize: '0.6875rem',
                      fontWeight: 800,
                    }}
                  >
                    {summary.collection_rate}% Collection Rate
                  </span>
                </div>

                <h1
                  style={{
                    fontFamily: 'Georgia, serif', fontWeight: 500, lineHeight: 1.08,
                    fontSize: 'clamp(2rem, 5vw, 2.75rem)',
                    margin: '0 0 0.5rem',
                    letterSpacing: '-0.025em',
                    fontVariantNumeric: 'tabular-nums',
                  }}
                >
                  {formatCurrency(summary.collected_rent)}
                </h1>
              </div>

              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  fontSize: '0.8125rem',
                  flexWrap: 'wrap',
                  gap: '0.25rem 0.5rem',
                  opacity: 0.95,
                  paddingTop: '0.5rem',
                  borderTop: '1px solid rgba(255, 255, 255, 0.15)',
                }}
              >
                <span>Target: <strong>{formatCurrency(summary.expected_rent)}</strong></span>
                <span>Pending: <strong>{formatCurrency(summary.pending_rent)}</strong></span>
                <span>Net NOI: <strong>{formatCurrency(summary.net_income)}</strong></span>
              </div>
            </div>

            {/* Right: 4 Sleek KPI Tiles */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', overflowWrap: 'anywhere', gap: '0.75rem' }}>
              {/* Occupancy */}
              <div
                className="card card-hover"
                onClick={() => navigate('/owner/units')}
                style={{
                  padding: '0.875rem 1rem',
                  cursor: 'pointer',
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'space-between',
                  borderRadius: '0.75rem',
                  border: '1px solid rgb(var(--card-border))',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.25rem' }}>
                  <span style={{ fontSize: '0.75rem', fontWeight: 700, color: 'rgb(var(--muted-foreground))' }}>Occupancy Rate</span>
                  <div style={{ width: 28, height: 28, borderRadius: 8, background: '#ECFDF5', display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#059669' }}>
                    <Users size={15} />
                  </div>
                </div>
                <p style={{ fontWeight: 800, fontSize: '1.375rem', margin: '0 0 0.125rem', fontVariantNumeric: 'tabular-nums', color: 'rgb(var(--foreground))' }}>
                  {summary.occupancy_rate}%
                </p>
                <p style={{ fontSize: '0.6875rem', color: 'rgb(var(--muted-foreground))', margin: 0 }}>
                  {summary.occupied_units} of {summary.total_units} filled
                </p>
              </div>

              {/* Expenses */}
              <div
                className="card card-hover"
                onClick={() => navigate('/owner/expenses')}
                style={{
                  padding: '0.875rem 1rem',
                  cursor: 'pointer',
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'space-between',
                  borderRadius: '0.75rem',
                  border: '1px solid rgb(var(--card-border))',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.25rem' }}>
                  <span style={{ fontSize: '0.75rem', fontWeight: 700, color: 'rgb(var(--muted-foreground))' }}>OPEX Expenses</span>
                  <div style={{ width: 28, height: 28, borderRadius: 8, background: '#FFF1F2', display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#E11D48' }}>
                    <TrendingDown size={15} />
                  </div>
                </div>
                <p style={{ fontWeight: 800, fontSize: '1.375rem', margin: '0 0 0.125rem', fontVariantNumeric: 'tabular-nums', color: 'rgb(var(--foreground))' }}>
                  {formatCurrency(summary.total_expenses)}
                </p>
                <p style={{ fontSize: '0.6875rem', color: '#059669', margin: 0, fontWeight: 600 }}>
                  Net: {formatCurrency(summary.net_income)}
                </p>
              </div>

              {/* Expected Target */}
              <div
                className="card card-hover"
                onClick={() => navigate('/owner/rent')}
                style={{
                  padding: '0.875rem 1rem',
                  cursor: 'pointer',
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'space-between',
                  borderRadius: '0.75rem',
                  border: '1px solid rgb(var(--card-border))',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.25rem' }}>
                  <span style={{ fontSize: '0.75rem', fontWeight: 700, color: 'rgb(var(--muted-foreground))' }}>Expected Target</span>
                  <div style={{ width: 28, height: 28, borderRadius: 8, background: 'rgb(var(--accent))', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'rgb(var(--accent-foreground))' }}>
                    <CreditCard size={15} />
                  </div>
                </div>
                <p style={{ fontWeight: 800, fontSize: '1.375rem', margin: '0 0 0.125rem', fontVariantNumeric: 'tabular-nums', color: 'rgb(var(--foreground))' }}>
                  {formatCurrency(summary.expected_rent)}
                </p>
                <p style={{ fontSize: '0.6875rem', color: 'rgb(var(--muted-foreground))', margin: 0 }}>
                  Monthly Projected Target
                </p>
              </div>

              {/* Maintenance */}
              <div
                className="card card-hover"
                onClick={() => navigate('/owner/maintenance')}
                style={{
                  padding: '0.875rem 1rem',
                  cursor: 'pointer',
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'space-between',
                  borderRadius: '0.75rem',
                  border: '1px solid rgb(var(--card-border))',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.25rem' }}>
                  <span style={{ fontSize: '0.75rem', fontWeight: 700, color: 'rgb(var(--muted-foreground))' }}>Repairs Queue</span>
                  <div style={{ width: 28, height: 28, borderRadius: 8, background: '#FEF3C7', display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#D97706' }}>
                    <Wrench size={15} />
                  </div>
                </div>
                <p style={{ fontWeight: 800, fontSize: '1.375rem', margin: '0 0 0.125rem', fontVariantNumeric: 'tabular-nums', color: 'rgb(var(--foreground))' }}>
                  {summary.alerts.open_maintenance}
                </p>
                <p style={{ fontSize: '0.6875rem', color: 'rgb(var(--muted-foreground))', margin: 0 }}>
                  Open tickets pending
                </p>
              </div>
            </div>
          </div>

          {/* COMMAND CENTER QUICK ACTION HUB */}
          <div>
            <p
              style={{
                fontSize: '0.6875rem',
                fontWeight: 800,
                textTransform: 'uppercase',
                color: 'rgb(var(--muted-foreground))',
                letterSpacing: '0.06em',
                margin: '0 0 0.5rem',
              }}
            >
              Operations & Quick Actions
            </p>
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 140px), 1fr))',
                gap: '0.625rem',
              }}
            >
              {[
                { label: 'Generate Rent', icon: <IndianRupee size={16} aria-hidden="true" />, desc: 'Batch invoice cycle', to: '/owner/rent/generate' },
                { label: 'Verify Claims', icon: <Clock size={16} aria-hidden="true" />, desc: 'Tenant payment proofs', to: '/owner/rent?status=under_review' },
                { label: 'Record Expense', icon: <ReceiptIndianRupee size={16} aria-hidden="true" />, desc: 'Disburse OPEX bill', to: '/owner/expenses' },
                { label: 'Add Resident', icon: <Users size={16} aria-hidden="true" />, desc: 'New tenant profile', to: '/owner/tenants/new' },
                { label: 'New Lease', icon: <FileText size={16} aria-hidden="true" />, desc: 'Rental agreement', to: '/owner/agreements' },
                { label: 'Announcements', icon: <Megaphone size={16} aria-hidden="true" />, desc: 'Broadcast to tenants', to: '/owner/announcements' },
              ].map((act) => (
                <button
                  key={act.label}
                  type="button"
                  onClick={() => navigate(act.to)}
                  className="card card-hover"
                  style={{
                    padding: '0.75rem',
                    display: 'flex',
                    flexDirection: 'column',
                    justifyContent: 'space-between',
                    minHeight: 88,
                    textAlign: 'left',
                    cursor: 'pointer',
                    borderRadius: '0.625rem',
                    border: '1px solid rgb(var(--card-border))',
                  }}
                >
                  <div
                    style={{
                      width: 32,
                      height: 32,
                      borderRadius: '0.5rem',
                      background: 'rgb(var(--accent))',
                      color: 'rgb(var(--accent-foreground))',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      marginBottom: '0.35rem',
                    }}
                  >
                    {act.icon}
                  </div>
                  <div>
                    <h4 style={{ fontSize: '0.8125rem', fontWeight: 800, margin: '0 0 0.1rem', color: 'rgb(var(--foreground))' }}>
                      {act.label}
                    </h4>
                    <p style={{ fontSize: '0.6875rem', color: 'rgb(var(--muted-foreground))', margin: 0 }}>
                      {act.desc}
                    </p>
                  </div>
                </button>
              ))}
            </div>
          </div>

          <section className="card min-w-0 px-4 py-4 sm:px-5" aria-labelledby="room-bookings-title">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="room-bookings-title" className="flex items-center gap-2 text-base font-bold">
                <CalendarClock size={19} aria-hidden="true" /> Room bookings
                {!!summary.new_booking_count && <span className="badge">{summary.new_booking_count} new</span>}
              </h2>
              <Link to="/owner/room-bookings" className="btn btn-secondary btn-sm">Manage bookings <ArrowRight size={15} aria-hidden="true" /></Link>
            </div>
            {summary.room_requests?.length ? (
              <ul className="mt-3 grid gap-2">
                {summary.room_requests.map(request => (
                  <li key={request.id}>
                    <Link to={`/owner/room-bookings?request=${request.id}`} className="grid gap-1 rounded-xl border p-3">
                      <strong className="break-words">{request.property_name} · {unitSpaceLabel(request)}</strong>
                      <span className="text-sm break-words">{request.full_name} · Move-in {bookingDate(request.move_in_date)}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            ) : <p className="mt-3 text-sm text-[rgb(var(--muted-foreground))]">No new booking requests.</p>}
          </section>

          <section
            className="card min-w-0 px-4 py-4 sm:px-5"
            aria-labelledby="upcoming-availability-title"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="upcoming-availability-title" className="flex min-w-0 items-center gap-2 text-base font-bold">
                <CalendarClock size={19} className="shrink-0 text-[rgb(var(--accent-foreground))]" aria-hidden="true" />
                Upcoming availability
              </h2>
              <Link
                to={selectedProp ? `/owner/units?property_id=${encodeURIComponent(selectedProp)}` : '/owner/units'}
                className="btn btn-secondary btn-sm"
              >
                Manage units <ArrowRight size={15} aria-hidden="true" />
              </Link>
            </div>
            {upcomingRooms.length > 0 ? (
              <ul className="mt-3 grid gap-2" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 18rem), 1fr))' }}>
                {upcomingRooms.map(room => {
                  const params = new URLSearchParams({ property_id: room.property_id, notice: room.id })
                  return (
                    <li key={room.id} className="min-w-0">
                      <Link to={`/owner/units?${params}`} className="grid gap-2 rounded-xl border border-[rgb(var(--border))] p-3 hover:border-[rgb(var(--ring))]">
                        <div className="flex min-w-0 items-center justify-between gap-2">
                          <div className="min-w-0">
                            <p className="break-words font-bold">{unitSpaceLabel(room)}</p>
                            {(room.property_name || room.tenant_name) && (
                              <p className="break-words text-xs text-[rgb(var(--muted-foreground))]">
                                {[room.property_name, room.tenant_name].filter(Boolean).join(' · ')}
                              </p>
                            )}
                          </div>
                          <ChevronRight size={17} className="shrink-0" aria-hidden="true" />
                        </div>
                        <MoveOutDates notice={room} />
                      </Link>
                    </li>
                  )
                })}
              </ul>
            ) : (
              <p className="mt-3 text-sm text-[rgb(var(--muted-foreground))]">No vacate dates recorded.</p>
            )}
          </section>

          {/* MONTHLY FINANCIAL CASH FLOW ANALYTICS CHART */}
          {summary.monthly_trend && summary.monthly_trend.length > 0 && (
            <div
              className="card card-hover"
              onClick={() => navigate('/owner/reports')}
              style={{ padding: '1.25rem', width: '100%', cursor: 'pointer', borderRadius: '0.875rem', border: '1px solid rgb(var(--card-border))' }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem 1rem', marginBottom: '1rem' }}>
                <div>
                  <h2
                    style={{
                      fontSize: '1rem',
                      fontWeight: 800,
                      margin: 0,
                      letterSpacing: '-0.01em',
                      display: 'flex',
                      alignItems: 'center',
                      gap: '0.5rem',
                      color: 'rgb(var(--foreground))',
                    }}
                  >
                    <BarChart3 size={18} color="rgb(var(--foreground))" /> Cash Flow Analytics & NOI Curve
                  </h2>
                  <p style={{ fontSize: '0.75rem', color: 'rgb(var(--muted-foreground))', margin: '0.125rem 0 0' }}>
                    Historical collections vs expenses • Tap to view deep BI intelligence reports
                  </p>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '0.25rem', color: 'rgb(var(--accent-foreground))', fontSize: '0.8125rem', fontWeight: 700 }}>
                  <span>Full BI Hub</span>
                  <ChevronRight size={16} />
                </div>
              </div>

              <div style={{ width: '100%', height: 220 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={summary.monthly_trend} margin={{ top: 5, right: 10, left: 0, bottom: 0 }}>
                    <defs>
                      <linearGradient id="colorCollected" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#315e5d" stopOpacity={0.3} />
                        <stop offset="95%" stopColor="#315e5d" stopOpacity={0} />
                      </linearGradient>
                      <linearGradient id="colorExpenses" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#a16a36" stopOpacity={0.3} />
                        <stop offset="95%" stopColor="#a16a36" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgb(var(--card-border))" />
                    <XAxis dataKey="month" stroke="rgb(var(--muted-foreground))" fontSize={11} tickLine={false} />
                    <YAxis
                      stroke="rgb(var(--muted-foreground))"
                      fontSize={11}
                      tickLine={false}
                      tickFormatter={(v) => `₹${(v / 1000).toFixed(0)}k`}
                    />
                    <Tooltip
                      contentStyle={{
                        background: 'rgb(var(--card))',
                        border: '1px solid rgb(var(--card-border))',
                        borderRadius: '10px',
                        color: 'rgb(var(--foreground))',
                        fontSize: '12px',
                      }}
                      formatter={(value: any) => [formatCurrency(Number(value)), '']}
                    />
                    <Legend wrapperStyle={{ fontSize: '12px' }} />
                    <Area
                      type="monotone"
                      dataKey="collected"
                      name="Collected Rent"
                      stroke="#315e5d"
                      strokeWidth={2.5}
                      fillOpacity={1}
                      fill="url(#colorCollected)"
                    />
                    <Area
                      type="monotone"
                      dataKey="expenses"
                      name="Expenses"
                      stroke="#a16a36"
                      strokeWidth={2}
                      fillOpacity={1}
                      fill="url(#colorExpenses)"
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}

          {/* 2-COLUMN SECTION: BUILDINGS PORTFOLIO & ATTENTION RADAR */}
          <div className="responsive-two-col">
            {/* Buildings List & Floor Matrix Shortcut */}
            <div>
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  marginBottom: '0.625rem',
                  padding: '0 0.25rem',
                }}
              >
                <h2 style={{ fontSize: '1rem', fontWeight: 800, margin: 0, letterSpacing: '-0.01em', color: 'rgb(var(--foreground))' }}>
                  Buildings Portfolio ({properties.length})
                </h2>
                <button
                  onClick={() => navigate('/owner/properties')}
                  style={{
                    background: 'none',
                    border: 'none',
                    cursor: 'pointer',
                    color: 'rgb(var(--accent-foreground))',
                    fontSize: '0.8125rem',
                    fontWeight: 700,
                  }}
                >
                  Manage all →
                </button>
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.625rem' }}>
                {properties.map((p) => (
                  <div
                    key={p.id}
                    className="card card-hover"
                    onClick={() => navigate(`/owner/properties/${p.id}`)}
                    style={{
                      padding: '0.875rem 1rem',
                      display: 'flex',
                      alignItems: 'center',
                      gap: '0.875rem',
                      cursor: 'pointer',
                      borderRadius: '0.75rem',
                      border: '1px solid rgb(var(--card-border))',
                    }}
                  >
                    <div
                      style={{
                        width: 42,
                        height: 42,
                        borderRadius: 12,
                        background: 'rgb(var(--primary))',
                        color: 'white',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        flexShrink: 0,
                      }}
                    >
                      <Building2 size={20} />
                    </div>

                    <div style={{ flex: 1, minWidth: 0 }}>
                      <h3
                        style={{
                          fontWeight: 800,
                          fontSize: '0.9375rem',
                          margin: '0 0 0.125rem',
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                          color: 'rgb(var(--foreground))',
                        }}
                      >
                        {p.name}
                      </h3>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontSize: '0.75rem', color: 'rgb(var(--muted-foreground))' }}>
                        <span>{p.total_units} Flats</span>
                        <span>•</span>
                        <span style={{ color: p.occupancy_rate >= 80 ? '#059669' : '#D97706', fontWeight: 600 }}>
                          {p.occupied_units} Occupied ({p.occupancy_rate}%)
                        </span>
                      </div>
                    </div>

                    <ChevronRight size={18} color="#94A3B8" />
                  </div>
                ))}
              </div>
            </div>

            {/* Attention & Action Items Radar */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.625rem' }}>
              <div style={{ padding: '0 0.25rem' }}>
                <h2 style={{ fontSize: '1rem', fontWeight: 800, margin: '0 0 0.625rem', letterSpacing: '-0.01em', color: 'rgb(var(--foreground))' }}>
                  Attention Radar & Alerts
                </h2>
              </div>

              {/* Pending Payment Verification Alert */}
              {summary.alerts.under_review_invoices && summary.alerts.under_review_invoices > 0 ? (
                <div
                  className="card card-hover"
                  onClick={() => navigate('/owner/rent?status=under_review')}
                  style={{
                    padding: '0.875rem 1rem',
                    borderLeft: '4px solid #F59E0B',
                    background: '#FFFBEB',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    cursor: 'pointer',
                    borderRadius: '0.75rem',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                    <Clock size={18} color="#D97706" />
                    <div>
                      <p style={{ fontWeight: 800, fontSize: '0.875rem', margin: 0, color: '#92400E' }}>
                        {summary.alerts.under_review_invoices} Tenant Payment Proof(s) Awaiting Approval
                      </p>
                      <p style={{ fontSize: '0.6875rem', color: '#B45309', margin: '0.125rem 0 0' }}>
                        Inspect uploaded screenshot and 1-click issue receipts
                      </p>
                    </div>
                  </div>
                  <ChevronRight size={16} color="#D97706" />
                </div>
              ) : null}

              {summary.alerts.overdue_invoices > 0 ? (
                <div
                  className="card card-hover"
                  onClick={() => navigate('/owner/rent?status=overdue')}
                  style={{
                    padding: '0.875rem 1rem',
                    borderLeft: '4px solid #E11D48',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    cursor: 'pointer',
                    borderRadius: '0.75rem',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                    <AlertTriangle size={18} color="#E11D48" />
                    <div>
                      <p style={{ fontWeight: 800, fontSize: '0.875rem', margin: 0, color: 'rgb(var(--foreground))' }}>
                        {summary.alerts.overdue_invoices} Overdue Rent Invoice(s)
                      </p>
                      <p style={{ fontSize: '0.6875rem', color: 'rgb(var(--muted-foreground))', margin: '0.125rem 0 0' }}>
                        Tap to send automated WhatsApp / SMS reminders
                      </p>
                    </div>
                  </div>
                  <ChevronRight size={16} color="#94A3B8" />
                </div>
              ) : (
                <div
                  className="card card-hover"
                  onClick={() => navigate('/owner/rent')}
                  style={{
                    padding: '0.875rem 1rem',
                    borderLeft: '4px solid #10B981',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    cursor: 'pointer',
                    borderRadius: '0.75rem',
                  }}
                >
                  <div>
                    <p style={{ fontWeight: 700, fontSize: '0.8125rem', margin: 0, color: '#059669', display: 'flex', alignItems: 'center', gap: '0.375rem' }}>
                      <CheckCircle2 size={15} /> All Active Invoices Up to Date
                    </p>
                    <p style={{ fontSize: '0.6875rem', color: 'rgb(var(--muted-foreground))', margin: '0.125rem 0 0' }}>
                      Zero overdue invoices • 100% financial health
                    </p>
                  </div>
                  <ChevronRight size={16} color="#94A3B8" />
                </div>
              )}

              {summary.alerts.open_maintenance > 0 && (
                <div
                  className="card card-hover"
                  onClick={() => navigate('/owner/maintenance?status=open')}
                  style={{
                    padding: '0.875rem 1rem',
                    borderLeft: '4px solid #D97706',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    cursor: 'pointer',
                    borderRadius: '0.75rem',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                    <Wrench size={18} color="#D97706" />
                    <div>
                      <p style={{ fontWeight: 800, fontSize: '0.875rem', margin: 0, color: 'rgb(var(--foreground))' }}>
                        {summary.alerts.open_maintenance} Open Maintenance Ticket(s)
                      </p>
                      <p style={{ fontSize: '0.6875rem', color: 'rgb(var(--muted-foreground))', margin: '0.125rem 0 0' }}>
                        Requires technician assignment and repair conversion
                      </p>
                    </div>
                  </div>
                  <ChevronRight size={16} color="#94A3B8" />
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </MobilePage>
  )
}
