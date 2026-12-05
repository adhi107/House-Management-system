import React, { useState, useEffect, useMemo } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import {
  Plus,
  Building2,
  Layers,
  Edit3,
  MapPin,
  DollarSign,
  TrendingUp,
  UserCheck,
  Home,
  Zap,
  Wrench,
  Receipt,
  FileText,
  UserPlus,
  Phone,
  MessageSquare,
  ExternalLink,
  ShieldCheck,
  CheckCircle2,
  AlertTriangle,
  Navigation,
  Share2, UserRound } from 'lucide-react'
import { propertyApi, unitApi, tenantApi, expenseApi, maintenanceApi } from '../../api/client'
import { Property, Floor, Unit, Tenant } from '../../types'
import { MobilePage } from '../../components/layout/AppShell'
import { MobileHeader } from '../../components/navigation'
import { formatCurrency, formatDate, ErrorState, SkeletonCard, ProgressBar, EmptyState, Modal } from '../../components/ui'
import { EditPropertyModal } from '../../components/properties/EditPropertyModal'
import EditUnitModal from './EditUnitModal'
import { MoveOutDates, MoveOutNoticeModal, UnitMoveOutNotice } from '../../components/units/MoveOutNotice'
import { SharingSelect, SharedRoomCounts, isSharedProperty, unitSpaceLabel } from '../../components/units/SharingSelect'
import { UnitStatusBadge, unitStatusColors } from '../../components/units/UnitStatus'
import { useToast } from '../../contexts/ToastContext'

export default function PropertyDetailPage() {
  const { propertyId } = useParams<{ propertyId: string }>()
  const navigate = useNavigate()
  const { success, error: showError } = useToast()

  const [property, setProperty] = useState<(Property & { floors: Floor[] }) | null>(null)
  const [unassignedTenants, setUnassignedTenants] = useState<Tenant[]>([])
  const [activeIssuesCount, setActiveIssuesCount] = useState(0)
  const [totalExpenses, setTotalExpenses] = useState(0)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState(false)

  // Modals
  const [showEditModal, setShowEditModal] = useState(false)
  const [selectedUnit, setSelectedUnit] = useState<Unit | null>(null)
  const [noticeUnit, setNoticeUnit] = useState<Unit | null>(null)
  const [editingUnit, setEditingUnit] = useState<any | null>(null)
  const [showAddUnitModal, setShowAddUnitModal] = useState(false)
  const [assigningUnit, setAssigningUnit] = useState<any | null>(null)

  // Add Unit Form State
  const [newUnitNumber, setNewUnitNumber] = useState('')
  const [newFloorNumber, setNewFloorNumber] = useState('1')
  const [newUnitType, setNewUnitType] = useState('2BHK')
  const [newSharing, setNewSharing] = useState<string>()
  const [newMaintenance, setNewMaintenance] = useState('0')
  const [newArea, setNewArea] = useState('')
  const [newMonthlyRent, setNewMonthlyRent] = useState('')
  const [newDeposit, setNewDeposit] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)

  // Assign Tenant State
  const [selectedTenantId, setSelectedTenantId] = useState('')
  const [joiningDate, setJoiningDate] = useState(new Date().toISOString().split('T')[0])
  const [rentDueDay, setRentDueDay] = useState('5')

  const loadData = async () => {
    if (!propertyId) return
    setIsLoading(true)
    setError(false)
    try {
      const [propRes, tenRes, expRes, maintRes] = await Promise.all([
        propertyApi.get(propertyId),
        tenantApi.list({ unassigned: true }),
        expenseApi.list({ property_id: propertyId }),
        maintenanceApi.list({ property_id: propertyId }),
      ])
      setProperty(propRes.data.data)
      setUnassignedTenants(tenRes.data.data || [])
      setTotalExpenses(expRes.data.total_amount || 0)
      
      const maintList = maintRes.data.data || []
      const activeCount = maintList.filter((m: any) => m.status !== 'completed' && m.status !== 'cancelled').length
      setActiveIssuesCount(activeCount)
    } catch {
      setError(true)
    } finally {
      setIsLoading(false)
    }
  }

  useEffect(() => {
    loadData()
  }, [propertyId])

  // BI Metrics
  const biMetrics = useMemo(() => {
    if (!property) return null
    const totalUnits = property.total_units || 0
    const occupied = property.occupied_units || 0
    const vacant = property.vacant_units || 0
    const occRate = property.occupancy_rate || 0

    // Calculate total potential monthly revenue
    let totalPotentialRent = 0
    let currentContractedRent = 0

    if (property.floors) {
      property.floors.forEach((f) => {
        f.units.forEach((u: any) => {
          totalPotentialRent += u.monthly_rent || 0
          if (u.status === 'occupied') {
            currentContractedRent += u.monthly_rent || 0
          }
        })
      })
    }

    const netOperatingIncome = currentContractedRent - totalExpenses

    return {
      totalUnits,
      occupied,
      vacant,
      occRate,
      totalPotentialRent: totalPotentialRent || property.monthly_rent,
      currentContractedRent,
      totalExpenses,
      netOperatingIncome,
    }
  }, [property, totalExpenses])

  const sharing = newSharing ?? (isSharedProperty(property?.property_type) ? '1' : '')

  const handleAddUnit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!propertyId || !newUnitNumber || !newMonthlyRent) {
      showError('Please provide unit number and rent amount')
      return
    }

    setIsSubmitting(true)
    try {
      await unitApi.create({
        property_id: propertyId,
        unit_number: newUnitNumber,
        floor_number: Number(newFloorNumber),
        unit_type: sharing ? "Room" : newUnitType,
        sharing_capacity: sharing ? Number(sharing) : undefined,
        monthly_rent: Number(newMonthlyRent),
        maintenance_charge: Number(newMaintenance),
        security_deposit: newDeposit === "" ? Number(newMonthlyRent) * 2 : Number(newDeposit),
        area_sqft: newArea ? Number(newArea) : undefined,
      })
      success(`Unit ${newUnitNumber} added to building!`)
      setShowAddUnitModal(false)
      setNewUnitNumber('')
      setNewMonthlyRent('')
      setNewDeposit('')
      setNewMaintenance('0')
      setNewArea('')
      loadData()
    } catch (err: any) {
      showError(err.response?.data?.detail || 'Failed to add unit')
    } finally {
      setIsSubmitting(false)
    }
  }

  const handleAssignTenant = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!assigningUnit || !selectedTenantId) {
      showError('Please select a tenant')
      return
    }

    setIsSubmitting(true)
    try {
      await tenantApi.assign({
        tenant_id: selectedTenantId,
        unit_id: assigningUnit._id || assigningUnit.id,
        property_id: propertyId!,
        monthly_rent: assigningUnit.monthly_rent,
        maintenance_charge: assigningUnit.maintenance_charge || 0,
        security_deposit: assigningUnit.security_deposit || assigningUnit.monthly_rent * 2,
        rent_due_day: parseInt(rentDueDay) || 5,
        joining_date: joiningDate,
      })
      success('Tenant assigned successfully!')
      setAssigningUnit(null)
      setSelectedTenantId('')
      loadData()
    } catch (err: any) {
      showError(err.response?.data?.detail || 'Failed to assign tenant')
    } finally {
      setIsSubmitting(false)
    }
  }

  const handleVacateUnit = async (unit: any) => {
    if (!unit.tenant_id) return
    if (!window.confirm(`Are you sure you want to vacate Flat ${unit.unit_number}?`)) return
    try {
      await tenantApi.vacate(unit.tenant_id)
      success(`Flat ${unit.unit_number} marked vacant!`)
      setSelectedUnit(null)
      loadData()
    } catch (err: any) {
      showError(err.response?.data?.detail || 'Failed to vacate unit')
    }
  }

  return (
    <MobilePage
      role="owner"
      header={
        <MobileHeader
          title={property?.name || 'Building Details'}
          showBack
          rightAction={
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.375rem' }}>
              <button
                className="btn btn-secondary btn-sm"
                onClick={() => setShowEditModal(true)}
                style={{ gap: '0.25rem' }}
              >
                <Edit3 size={14} /> Edit
              </button>
              <button
                className="btn btn-primary btn-sm"
                onClick={() => setShowAddUnitModal(true)}
                style={{ gap: '0.25rem' }}
              >
                <Plus size={14} /> Unit
              </button>
            </div>
          }
        />
      }
    >
      {/* Desktop Header */}
      <div className="hidden-mobile" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '1.25rem' }}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <h1 style={{ fontSize: '1.375rem', fontWeight: 900, margin: 0, color: 'rgb(var(--foreground))' }}>
              {property?.name || 'Property Details'}
            </h1>
            <span style={{ fontSize: '0.6875rem', fontWeight: 800, padding: '0.15rem 0.5rem', borderRadius: '1rem', background: 'rgb(var(--info-light))', color: 'rgb(var(--info-foreground))', border: '1px solid #BFDBFE' }}>
              {property?.total_floors || 1} Floors • {property?.total_units || 0} rentable spaces
            </span>
          </div>
          <p style={{ fontSize: '0.8125rem', color: 'rgb(var(--muted-foreground))', margin: '0.2rem 0 0', display: 'flex', alignItems: 'center', gap: '0.25rem' }}>
            <MapPin size={13} color="#2563EB" /> {property?.address}, {property?.city}, {property?.state} {property?.pincode}
          </p>
        </div>

        <div style={{ display: 'flex', gap: '0.5rem' }}>
          <button
            className="btn btn-secondary btn-sm"
            onClick={() => navigate(`/owner/rent/generate?property_id=${propertyId}`)}
            style={{ gap: '0.375rem', fontWeight: 600, color: 'rgb(var(--info-foreground))', background: 'rgb(var(--info-light))', borderColor: 'rgb(var(--border))' }}
          >
            <Zap size={15} aria-hidden="true" /> Generate invoices
          </button>
          <button
            className="btn btn-secondary btn-sm"
            onClick={() => setShowEditModal(true)}
            style={{ gap: '0.375rem', fontWeight: 600 }}
          >
            <Edit3 size={14} /> Edit Building
          </button>
          <button
            className="btn btn-primary btn-sm"
            onClick={() => setShowAddUnitModal(true)}
            style={{ gap: '0.375rem', fontWeight: 700 }}
          >
            <Plus size={14} /> Add Flat
          </button>
        </div>
      </div>

      {isLoading ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          <SkeletonCard />
          <SkeletonCard />
        </div>
      ) : error ? (
        <ErrorState onRetry={loadData} />
      ) : property && biMetrics ? (
        <>
          {/* BI FINANCIAL & OPERATIONAL KPI CARDS */}
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))',
              gap: '0.75rem',
              marginBottom: '1rem',
            }}
          >
            <div className="card" style={{ padding: '0.875rem 1rem', borderLeft: '4px solid #10B981', background: 'rgb(var(--card))' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.2rem' }}>
                <span style={{ fontSize: '0.6875rem', fontWeight: 700, color: 'rgb(var(--muted-foreground))', textTransform: 'uppercase' }}>Occupancy Rate</span>
                <CheckCircle2 size={16} color="#10B981" />
              </div>
              <div style={{ fontSize: '1.375rem', fontWeight: 900, color: 'rgb(var(--foreground))', fontVariantNumeric: 'tabular-nums' }}>
                {biMetrics.occRate.toFixed(0)}%
              </div>
              <p style={{ fontSize: '0.6875rem', color: '#059669', margin: '0.1rem 0 0', fontWeight: 600 }}>
                {biMetrics.occupied}/{biMetrics.totalUnits} Units Occupied
              </p>
            </div>

            <div className="card" style={{ padding: '0.875rem 1rem', borderLeft: '4px solid #3B82F6', background: 'rgb(var(--card))' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.2rem' }}>
                <span style={{ fontSize: '0.6875rem', fontWeight: 700, color: 'rgb(var(--muted-foreground))', textTransform: 'uppercase' }}>Contracted Rent</span>
                <DollarSign size={16} color="#3B82F6" />
              </div>
              <div style={{ fontSize: '1.375rem', fontWeight: 900, color: 'rgb(var(--foreground))', fontVariantNumeric: 'tabular-nums' }}>
                {formatCurrency(biMetrics.currentContractedRent)}
              </div>
              <p style={{ fontSize: '0.6875rem', color: 'rgb(var(--muted-foreground))', margin: '0.1rem 0 0' }}>
                Potential: {formatCurrency(biMetrics.totalPotentialRent)}/mo
              </p>
            </div>

            <div className="card" style={{ padding: '0.875rem 1rem', borderLeft: '4px solid #F59E0B', background: 'rgb(var(--card))' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.2rem' }}>
                <span style={{ fontSize: '0.6875rem', fontWeight: 700, color: 'rgb(var(--muted-foreground))', textTransform: 'uppercase' }}>Active Repairs</span>
                <Wrench size={16} color="#F59E0B" />
              </div>
              <div style={{ fontSize: '1.375rem', fontWeight: 900, color: activeIssuesCount > 0 ? '#B45309' : '#0F172A', fontVariantNumeric: 'tabular-nums' }}>
                {activeIssuesCount} Open
              </div>
              <p style={{ fontSize: '0.6875rem', color: 'rgb(var(--muted-foreground))', margin: '0.1rem 0 0' }}>
                <button
                  type="button"
                  onClick={() => navigate('/owner/maintenance')}
                  style={{ background: 'none', border: 'none', padding: 0, color: 'rgb(var(--info-foreground))', fontWeight: 600, fontSize: '0.6875rem', cursor: 'pointer' }}
                >
                  View tickets →
                </button>
              </p>
            </div>

            <div className="card" style={{ padding: '0.875rem 1rem', borderLeft: '4px solid #8B5CF6', background: 'rgb(var(--card))' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.2rem' }}>
                <span style={{ fontSize: '0.6875rem', fontWeight: 700, color: 'rgb(var(--muted-foreground))', textTransform: 'uppercase' }}>Building OPEX</span>
                <Receipt size={16} color="#8B5CF6" />
              </div>
              <div style={{ fontSize: '1.375rem', fontWeight: 900, color: 'rgb(var(--foreground))', fontVariantNumeric: 'tabular-nums' }}>
                {formatCurrency(totalExpenses)}
              </div>
              <p style={{ fontSize: '0.6875rem', color: 'rgb(var(--muted-foreground))', margin: '0.1rem 0 0' }}>
                <button
                  type="button"
                  onClick={() => navigate('/owner/expenses')}
                  style={{ background: 'none', border: 'none', padding: 0, color: 'rgb(var(--info-foreground))', fontWeight: 600, fontSize: '0.6875rem', cursor: 'pointer' }}
                >
                  View expenses →
                </button>
              </p>
            </div>
          </div>

          {/* ADDRESS & LOCATION BAR WITH MAPS SHORTCUT */}
          <div
            className="card"
            style={{
              padding: '1rem',
              marginBottom: '1rem',
              background: 'rgb(var(--card))',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: '0.75rem',
            }}
          >
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', marginBottom: '0.25rem' }}>
                <MapPin size={15} color="#DC2626" />
                <span style={{ fontWeight: 800, fontSize: '0.875rem', color: 'rgb(var(--foreground))' }}>Address & Location</span>
              </div>
              <p style={{ fontSize: '0.8125rem', color: '#475569', margin: 0 }}>
                {property.address}, {property.city}, {property.state} {property.pincode}
              </p>
              {property.description && (
                <p style={{ fontSize: '0.75rem', color: 'rgb(var(--muted-foreground))', margin: '0.25rem 0 0' }}>
                  {property.description}
                </p>
              )}
            </div>

            <div style={{ display: 'flex', gap: '0.375rem' }}>
              <a
                href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${property.name} ${property.address} ${property.city}`)}`}
                target="_blank"
                rel="noopener noreferrer"
                className="btn btn-secondary btn-sm"
                style={{ fontSize: '0.75rem', gap: '0.25rem', textDecoration: 'none' }}
              >
                <Navigation size={13} /> Open in Maps
              </a>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setShowEditModal(true)}
                style={{ fontSize: '0.75rem', gap: '0.25rem' }}
              >
                <Edit3 size={13} /> Edit Info
              </button>
            </div>
          </div>

          {/* FLOORS & UNITS MATRIX SECTION */}
          <div className="card" style={{ padding: '1.25rem', background: 'rgb(var(--card))', borderRadius: '0.75rem', border: '1px solid rgb(var(--border))', marginBottom: '1.5rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.625rem', marginBottom: '1rem', borderBottom: '1px solid rgb(var(--border))', paddingBottom: '0.75rem' }}>
              <div>
                <h3 style={{ fontSize: '1rem', fontWeight: 800, margin: 0, color: 'rgb(var(--foreground))' }}>
                  Interactive Floor Stacking Matrix
                </h3>
                <p style={{ fontSize: '0.75rem', color: 'rgb(var(--muted-foreground))', margin: '0.1rem 0 0' }}>
                  Open a flat to view tenant details, assign a resident, or manage rent
                </p>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                <div style={{ display: 'flex', gap: '0.5rem', fontSize: '0.6875rem' }}>
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.25rem' }}>
                    <span style={{ width: 8, height: 8, borderRadius: '50%', background: unitStatusColors('occupied').accent }}></span> Occupied
                  </span>
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.25rem' }}>
                    <span style={{ width: 8, height: 8, borderRadius: '50%', background: unitStatusColors('vacant').accent }}></span> Vacant
                  </span>
                </div>
                <button className="btn btn-primary btn-sm" onClick={() => setShowAddUnitModal(true)} style={{ gap: '0.25rem', fontWeight: 700 }}>
                  <Plus size={14} /> Add Flat
                </button>
              </div>
            </div>

            {property.floors && property.floors.length > 0 ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
                {[...property.floors]
                  .sort((a, b) => b.floor_number - a.floor_number)
                  .map((floor) => {
                    const occCount = floor.units.filter(unit => unit.status === 'occupied').length
                    return (
                      <div
                        key={floor.floor_number}
                        style={{
                          background: 'rgb(var(--background))',
                          borderRadius: '0.75rem',
                          padding: '0.875rem',
                          border: '1px solid rgb(var(--border))',
                        }}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.625rem' }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                            <span style={{ fontWeight: 800, fontSize: '0.875rem', color: 'rgb(var(--foreground))' }}>
                              {floor.floor_number === 0 ? 'Ground floor' : `Floor ${floor.floor_number}`}
                            </span>
                            <span style={{ fontSize: '0.6875rem', color: 'rgb(var(--muted-foreground))' }}>
                              ({floor.units.length} {floor.units.some(unit => unit.room_group_id) ? "spaces" : "flats"})
                            </span>
                          </div>
                          <span style={{ fontSize: '0.75rem', fontWeight: 700, color: occCount === floor.units.length ? '#059669' : '#D97706' }}>
                            {occCount}/{floor.units.length} occupied
                          </span>
                        </div>

                        <SharedRoomCounts units={floor.units} />
                        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 190px), 1fr))', gap: '0.625rem' }}>
                          {floor.units.map(unit => {
                            const isOcc = unit.status === 'occupied'
                            const colors = unitStatusColors(unit.status)
                            return (
                              <div
                                key={unit.id}
                                role="button"
                                tabIndex={0}
                                onClick={() => setSelectedUnit(unit)}
                                onKeyDown={(event) => {
                                  if (event.key === 'Enter' || event.key === ' ') {
                                    event.preventDefault()
                                    setSelectedUnit(unit)
                                  }
                                }}
                                style={{
                                  padding: '0.75rem',
                                  borderRadius: '0.625rem',
                                  background: colors.background,
                                  border: `1.5px solid ${colors.border}`,
                                  cursor: 'pointer',
                                  transition: 'all 0.15s ease',
                                  display: 'flex',
                                  flexDirection: 'column',
                                  justifyContent: 'space-between',
                                  minHeight: 90,
                                }}
                                className="card-hover"
                              >
                                <div>
                                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.2rem' }}>
                                    <span style={{ fontWeight: 900, fontSize: '1.0625rem', color: 'rgb(var(--foreground))' }}>
                                      {unit.room_number ? unitSpaceLabel(unit) : unit.unit_number}
                                    </span>
                                    <UnitStatusBadge status={unit.status} />
                                  </div>

                                  <p style={{ fontWeight: 800, fontSize: '0.8125rem', margin: 0, color: colors.foreground, fontVariantNumeric: 'tabular-nums' }}>
                                    {formatCurrency(unit.monthly_rent)}/mo
                                  </p>
                                </div>

                                {isOcc && unit.planned_vacate_date && (
                                  <div className="mt-2"><MoveOutDates notice={unit} /></div>
                                )}

                                <div style={{ borderTop: `1px dashed ${colors.border}`, paddingTop: '0.35rem', marginTop: '0.35rem' }}>
                                  <p style={{ fontSize: '0.6875rem', color: colors.foreground, margin: 0, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                    {isOcc ? <><UserRound size={13} className="inline-icon" aria-hidden="true" />{unit.tenant_name || 'Resident'}</> : unit.transfer_reserved ? 'Reserved for transfer' : unit.booking_request_id ? 'Held for booking' : unit.status === 'vacant' ? 'Assign tenant' : unit.unit_type}
                                  </p>
                                </div>
                              </div>
                            )
                          })}
                        </div>
                      </div>
                    )
                  })}
              </div>
            ) : (
              <EmptyState
                icon={<Layers size={32} />}
                title="No units created for this property"
                description="Add flats and units to start collecting rent and assigning residents."
                action={
                  <button className="btn btn-primary btn-sm" onClick={() => setShowAddUnitModal(true)}>
                    <Plus size={15} /> Add First Unit
                  </button>
                }
              />
            )}
          </div>

          {/* UNIT DETAIL / QUICK ACTION MODAL */}
          {selectedUnit && (
            <Modal isOpen={true} onClose={() => setSelectedUnit(null)} title={`Flat ${selectedUnit.unit_number} Overview`} maxWidth="480px">
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.875rem' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', background: 'rgb(var(--background))', padding: '0.75rem', borderRadius: '0.5rem', border: '1px solid rgb(var(--border))' }}>
                  <div>
                    <h3 style={{ fontSize: '1.125rem', fontWeight: 900, margin: 0, color: 'rgb(var(--foreground))' }}>
                      Flat {selectedUnit.unit_number} ({selectedUnit.unit_type || '2BHK'})
                    </h3>
                    <p style={{ fontSize: '0.75rem', color: 'rgb(var(--muted-foreground))', margin: '0.1rem 0 0' }}>
                      {selectedUnit.floor_number === 0 ? 'Ground floor' : `Floor ${selectedUnit.floor_number}`} • {property.name}
                    </p>
                  </div>
                  <UnitStatusBadge status={selectedUnit.status} />
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.625rem', background: 'rgb(var(--card))', padding: '0.75rem', borderRadius: '0.5rem', border: '1px solid rgb(var(--border))' }}>
                  <div>
                    <span style={{ fontSize: '0.6875rem', color: 'rgb(var(--muted-foreground))', fontWeight: 600 }}>Monthly Rent:</span>
                    <p style={{ fontWeight: 800, fontSize: '1rem', margin: 0, color: 'rgb(var(--foreground))' }}>{formatCurrency(selectedUnit.monthly_rent)}</p>
                  </div>
                  <div>
                    <span style={{ fontSize: '0.6875rem', color: 'rgb(var(--muted-foreground))', fontWeight: 600 }}>Security Deposit:</span>
                    <p style={{ fontWeight: 800, fontSize: '1rem', margin: 0, color: '#059669' }}>{formatCurrency(selectedUnit.security_deposit || selectedUnit.monthly_rent * 2)}</p>
                  </div>
                </div>

                {selectedUnit.tenant_name ? (
                  <div style={{ background: '#ECFDF5', padding: '0.75rem', borderRadius: '0.5rem', border: '1px solid #A7F3D0' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.35rem' }}>
                      <div>
                        <span style={{ fontSize: '0.6875rem', color: '#047857', fontWeight: 700, textTransform: 'uppercase' }}>Current Resident</span>
                        <p style={{ fontWeight: 800, fontSize: '0.9375rem', color: '#065F46', margin: '0.1rem 0 0' }}>
                          <UserRound className="inline-icon" size={14} aria-hidden="true" />{selectedUnit.tenant_name}
                        </p>
                      </div>
                    </div>

                    {selectedUnit.tenant_phone && (
                      <div style={{ display: 'flex', gap: '0.375rem', marginTop: '0.35rem' }}>
                        <a
                          href={`https://wa.me/${selectedUnit.tenant_phone.replace(/\D/g, '')}`}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="btn btn-ghost btn-sm"
                          style={{ flex: 1, background: '#D1FAE5', color: '#059669', fontSize: '0.75rem', padding: '0.25rem 0.5rem', textDecoration: 'none', justifyContent: 'center' }}
                        >
                          <MessageSquare size={13} /> WhatsApp
                        </a>
                        <a
                          href={`tel:${selectedUnit.tenant_phone}`}
                          className="btn btn-ghost btn-sm"
                          style={{ flex: 1, background: '#D1FAE5', color: '#059669', fontSize: '0.75rem', padding: '0.25rem 0.5rem', textDecoration: 'none', justifyContent: 'center' }}
                        >
                          <Phone size={13} /> Call
                        </a>
                      </div>
                    )}
                  </div>
                ) : selectedUnit.status === 'vacant' && !selectedUnit.transfer_reserved ? (
                  <div style={{ background: unitStatusColors('vacant').background, padding: '0.75rem', borderRadius: '0.5rem', border: `1px solid ${unitStatusColors('vacant').border}` }}>
                    <p style={{ fontSize: '0.8125rem', color: unitStatusColors('vacant').foreground, margin: 0, fontWeight: 600 }}>
                      This flat is vacant and ready for tenant allocation.
                    </p>
                  </div>
                ) : null}

                <UnitMoveOutNotice unit={selectedUnit} onEdit={() => {
                  setSelectedUnit(null)
                  setNoticeUnit(selectedUnit)
                }} />

                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', justifyContent: 'space-between', alignItems: 'center', marginTop: '0.5rem', borderTop: '1px solid rgb(var(--border))', paddingTop: '0.75rem' }}>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => {
                      const u = selectedUnit
                      setSelectedUnit(null)
                      setEditingUnit({
                        ...u,
                        property_name: property?.name,
                      })
                    }}
                    style={{ gap: '0.35rem', fontWeight: 700, color: 'rgb(var(--info-foreground))', borderColor: 'rgb(var(--border))', background: 'rgb(var(--info-light))' }}
                  >
                    <Edit3 size={14} /> Edit Flat
                  </button>

                  <div style={{ display: 'flex', gap: '0.5rem' }}>
                    <button type="button" className="btn btn-secondary btn-sm" onClick={() => setSelectedUnit(null)}>
                      Close
                    </button>

                    {selectedUnit.status === 'vacant' && !selectedUnit.transfer_reserved ? (
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        onClick={() => {
                          const unitToAssign = selectedUnit
                          setSelectedUnit(null)
                          setAssigningUnit(unitToAssign)
                        }}
                        style={{ gap: '0.375rem', fontWeight: 700 }}
                      >
                        <UserPlus size={14} /> Assign Tenant
                      </button>
                    ) : selectedUnit.tenant_id ? (
                      <button
                        type="button"
                        className="btn btn-danger btn-sm"
                        onClick={() => handleVacateUnit(selectedUnit)}
                        style={{ fontWeight: 700 }}
                      >
                        Vacate Flat
                      </button>
                    ) : null}
                  </div>
                </div>
              </div>
            </Modal>
          )}

          {noticeUnit && (
            <MoveOutNoticeModal
              key={noticeUnit.id}
              unit={noticeUnit}
              onClose={() => setNoticeUnit(null)}
              onSaved={() => {
                setNoticeUnit(null)
                void loadData()
              }}
            />
          )}

          {/* EDIT FLAT MODAL */}
          <EditUnitModal
            unit={editingUnit}
            isOpen={!!editingUnit}
            onClose={() => setEditingUnit(null)}
            onSuccess={() => {
              loadData()
              setEditingUnit(null)
            }}
            onDeleteSuccess={() => {
              loadData()
              setEditingUnit(null)
            }}
          />

          {/* ADD FLAT MODAL */}
          <Modal isOpen={showAddUnitModal} onClose={() => setShowAddUnitModal(false)} title={`Add ${isSharedProperty(property.property_type) ? "Room" : "Flat"} to ${property.name}`} maxWidth="520px">
            <form className="flex flex-col gap-4 pb-[var(--safe-bottom)] sm:pb-0" onSubmit={handleAddUnit}>
              <div className="grid grid-cols-2 gap-3">
                <div className="form-group">
                  <label htmlFor="add-flat-number" className="input-label" style={{ fontWeight: 700, fontSize: '0.8125rem' }}>Flat number *</label>
                  <input
                    id="add-flat-number"
                    name="unit_number"
                    type="text"
                    className="input"
                    required
                    placeholder="e.g. 101, 202, B-4"
                    value={newUnitNumber}
                    onChange={(e) => setNewUnitNumber(e.target.value)}
                  />
                </div>

                <div className="form-group">
                  <label htmlFor="add-flat-floor" className="input-label" style={{ fontWeight: 700, fontSize: '0.8125rem' }}>Floor *</label>
                  <input
                    id="add-flat-floor"
                    name="floor_number"
                    type="number"
                    inputMode="numeric"
                    className="input"
                    required
                    min={0}
                    max={100}
                    step={1}
                    aria-describedby="add-flat-floor-hint"
                    value={newFloorNumber}
                    onChange={(e) => setNewFloorNumber(e.target.value)}
                  />
                  <p id="add-flat-floor-hint" className="mt-1 text-xs text-[rgb(var(--muted-foreground))]">Use 0 for the ground floor.</p>
                </div>
              </div>

              <SharingSelect value={sharing} onChange={setNewSharing} />

              {!sharing && <div>
                <label className="input-label" style={{ fontWeight: 700, fontSize: '0.8125rem', marginBottom: '0.35rem', display: 'block' }}>
                  Configuration / Layout *
                </label>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem' }}>
                  {['1RK', '1BHK', '2BHK', '3BHK', '4BHK', 'Studio', 'Commercial', 'Penthouse'].map((type) => (
                    <button
                      key={type}
                      type="button"
                      onClick={() => setNewUnitType(type)}
                      style={{
                        padding: '0.3rem 0.65rem',
                        borderRadius: '0.375rem',
                        fontSize: '0.75rem',
                        fontWeight: newUnitType === type ? 800 : 500,
                        border: newUnitType === type ? '1.5px solid #2563EB' : '1px solid #E2E8F0',
                        background: newUnitType === type ? '#EFF6FF' : '#F8FAFC',
                        color: newUnitType === type ? '#1D4ED8' : '#334155',
                        cursor: 'pointer',
                        transition: 'all 0.15s ease',
                      }}
                    >
                      {type}
                    </button>
                  ))}
                </div>
              </div>}

              {/* Financials: Monthly Rent + Smart Deposit Multipliers */}
              <div style={{ background: 'rgb(var(--background))', padding: '0.75rem', borderRadius: '0.625rem', border: '1px solid rgb(var(--border))' }}>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: '0.75rem', marginBottom: '0.5rem' }}>
                  <div className="form-group">
                    <label className="input-label" style={{ fontWeight: 700, fontSize: '0.8125rem' }}>Monthly Rent (₹) *</label>
                    <input
                      type="number"
                      className="input"
                      required
                      placeholder="e.g. 18000"
                      min={0}
                      step="0.01"
                      value={newMonthlyRent}
                      onChange={(e) => {
                        const val = e.target.value
                        setNewMonthlyRent(val)
                        if (val && !isNaN(parseFloat(val))) {
                          setNewDeposit(String(parseFloat(val) * 2))
                        }
                      }}
                    />
                  </div>

                  <div className="form-group">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.2rem' }}>
                      <label className="input-label" style={{ fontWeight: 700, fontSize: '0.8125rem', margin: 0 }}>Security Deposit (₹)</label>
                    </div>
                    <input
                      type="number"
                      className="input"
                      placeholder="e.g. 36000"
                      min={0}
                      step="0.01"
                      value={newDeposit}
                      onChange={(e) => setNewDeposit(e.target.value)}
                    />
                  </div>
                </div>

                {/* Deposit Multiplier Quick Pills */}
                <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '0.35rem', fontSize: '0.6875rem' }}>
                  <span style={{ color: 'rgb(var(--muted-foreground))', fontWeight: 600 }}>Quick Deposit:</span>
                  {[
                    { label: '1x Rent', mul: 1 },
                    { label: '2x Rent', mul: 2 },
                    { label: '3x Rent', mul: 3 },
                    { label: '6x Rent', mul: 6 },
                  ].map((d) => (
                    <button
                      key={d.label}
                      type="button"
                      onClick={() => {
                        if (newMonthlyRent) {
                          setNewDeposit(String(parseFloat(newMonthlyRent) * d.mul))
                        }
                      }}
                      style={{
                        padding: '0.15rem 0.45rem',
                        borderRadius: '0.25rem',
                        fontSize: '0.6875rem',
                        background: 'rgb(var(--card))',
                        border: '1px solid rgb(var(--border))',
                        color: '#334155',
                        cursor: 'pointer',
                        fontWeight: 600,
                      }}
                    >
                      {d.label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Maintenance Surcharge & Carpet Area */}
              <div className="grid grid-cols-2 gap-3">
                <div className="form-group">
                  <label className="input-label" style={{ fontWeight: 700, fontSize: '0.8125rem' }}>Maintenance / Month (₹)</label>
                  <input
                    type="number"
                    className="input"
                    placeholder="0"
                    min={0}
                    step="0.01"
                    value={newMaintenance}
                    onChange={event => setNewMaintenance(event.target.value)}
                  />
                </div>

                <div className="form-group">
                  <label className="input-label" style={{ fontWeight: 700, fontSize: '0.8125rem' }}>Carpet Area (Sq. Ft.)</label>
                  <input
                    type="number"
                    className="input"
                    placeholder="e.g. 1150"
                    min={0}
                    step="0.01"
                    value={newArea}
                    onChange={event => setNewArea(event.target.value)}
                  />
                </div>
              </div>

              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem', marginTop: '0.5rem', borderTop: '1px solid rgb(var(--border))', paddingTop: '0.75rem' }}>
                <button type="button" className="btn btn-secondary" onClick={() => setShowAddUnitModal(false)}>
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={isSubmitting} style={{ fontWeight: 800, padding: '0.5rem 1.25rem', background: 'rgb(var(--primary))', borderColor: 'rgb(var(--primary))' }}>
                  {isSubmitting ? 'Creating...' : sharing ? 'Create room' : 'Create Flat'}
                </button>
              </div>
            </form>
          </Modal>

          {/* ASSIGN TENANT MODAL */}
          {assigningUnit && (
            <Modal isOpen={true} onClose={() => setAssigningUnit(null)} title={`Assign resident to ${unitSpaceLabel(assigningUnit)}`} maxWidth="480px">
              <form onSubmit={handleAssignTenant} style={{ display: 'flex', flexDirection: 'column', gap: '0.875rem' }}>
                <div className="form-group">
                  <label className="input-label">Select Tenant *</label>
                  <select
                    className="input"
                    value={selectedTenantId}
                    onChange={(e) => setSelectedTenantId(e.target.value)}
                    required
                  >
                    <option value="">-- Choose unassigned resident --</option>
                    {unassignedTenants.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.full_name} ({t.phone || 'No phone'})
                      </option>
                    ))}
                  </select>
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.75rem' }}>
                  <div className="form-group">
                    <label className="input-label">Move-In Date *</label>
                    <input
                      type="date"
                      className="input"
                      required
                      value={joiningDate}
                      onChange={(e) => setJoiningDate(e.target.value)}
                    />
                  </div>

                  <div className="form-group">
                    <label className="input-label">Rent Due Day of Month</label>
                    <input
                      type="number"
                      min={1}
                      max={28}
                      className="input"
                      required
                      value={rentDueDay}
                      onChange={(e) => setRentDueDay(e.target.value)}
                    />
                  </div>
                </div>

                <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem', marginTop: '0.5rem' }}>
                  <button type="button" className="btn btn-secondary" onClick={() => setAssigningUnit(null)}>
                    Cancel
                  </button>
                  <button type="submit" className="btn btn-primary" disabled={isSubmitting} style={{ fontWeight: 700 }}>
                    {isSubmitting ? 'Assigning...' : 'Confirm Assignment'}
                  </button>
                </div>
              </form>
            </Modal>
          )}

          {/* Edit Property Modal */}
          <EditPropertyModal
            property={property}
            isOpen={showEditModal}
            onClose={() => setShowEditModal(false)}
            onSuccess={(updated) => {
              setProperty((prev) => (prev ? { ...prev, ...updated } : null))
              success('Building details updated successfully!')
            }}
            onDeleteSuccess={() => {
              navigate('/owner/properties')
            }}
          />
        </>
      ) : null}
    </MobilePage>
  )
}
