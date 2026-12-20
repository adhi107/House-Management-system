import React, { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import {
  Building2,
  MapPin,
  Layers,
  ChevronRight,
  Check,
  ShieldCheck,
  Key,
  Eye,
  EyeOff,
  User,
  Phone,
  Mail,
  Briefcase,
  FileText,
  Home,
  Zap,
  Droplets,
  CheckCircle2,
  ArrowRight,
  Lock,
  Compass,
  DollarSign,
  AlertCircle,
  HelpCircle,
  Wifi,
  Shield, Store, BedDouble, Building, MoveVertical, Video, CarFront, Sun, Dumbbell, PlugZap, CreditCard, BarChart3, Wrench, Folder, Megaphone, TrendingUp, Bell, Settings, UserRound } from 'lucide-react'
import { getApiErrorMessage, propertyApi, tenantApi, unitApi } from '../../api/client'
import { bookingAmount, bookingDate, type BookingApplicant } from '../../api/roomBookings'
import { unitSpaceLabel } from '../../components/units/SharingSelect'
import type { Unit } from '../../types'
import { useToast } from '../../contexts/ToastContext'
import { useAuth } from '../../contexts/AuthContext'
import { MobilePage } from '../../components/layout/AppShell'
import { MobileHeader } from '../../components/navigation'
import { BuildingFloorPlanner } from '../../components/properties/BuildingFloorPlanner'
import { createInventoryPlan, toInventory, type InventoryPlan } from '../../components/properties/inventoryPlan'
import { TenantAssignmentFields, assignmentCharges, indiaToday, type AssignmentDraft, type BookingAssignment } from '../../components/tenants/TenantAssignmentFields'
import { LogoUpload } from '../../components/branding/LogoUpload'
import { isValidTemporaryPassword, TemporaryPasswordField, TenantCredentialsDialog, type TenantCredentials } from '../../components/tenants/TenantPortalDialogs'

// ================================================
// CONSTANTS & PRESETS
// ================================================

const PROPERTY_TYPES = [
  { id: 'apartment', label: 'Apartment Complex', icon: <Building2 size={18} aria-hidden="true" />, desc: 'Multi-unit residential flats' },
  { id: 'villa', label: 'Independent Villa', icon: <Home size={18} aria-hidden="true" />, desc: 'Standalone luxury home / bungalow' },
  { id: 'commercial', label: 'Commercial Plaza', icon: <Store size={18} aria-hidden="true" />, desc: 'Office spaces & retail shops' },
  { id: 'hostel', label: 'Hostel', icon: <BedDouble size={18} aria-hidden="true" />, desc: 'Rooms with individually assigned beds' },
  { id: 'pg', label: 'Paying Guest (PG)', icon: <BedDouble size={18} aria-hidden="true" />, desc: 'Private and shared accommodation' },
  { id: 'co_living', label: 'Co-living', icon: <UserRound size={18} aria-hidden="true" />, desc: 'Rooms and shared living spaces' },
  { id: 'independent', label: 'Independent House', icon: <Home size={18} aria-hidden="true" />, desc: 'Standalone residential rentals' },
  { id: 'other', label: 'Other Property', icon: <Building size={18} aria-hidden="true" />, desc: 'Custom room or whole-unit setup' },
  { id: 'gated', label: 'Gated Society', icon: <Building size={18} aria-hidden="true" />, desc: 'Private community towers' },
]

const POPULAR_CITIES = [
  { city: 'Hyderabad', state: 'Telangana', pin: '500001' },
  { city: 'Bengaluru', state: 'Karnataka', pin: '560001' },
  { city: 'Mumbai', state: 'Maharashtra', pin: '400001' },
  { city: 'Delhi NCR', state: 'Delhi', pin: '110001' },
  { city: 'Pune', state: 'Maharashtra', pin: '411001' },
  { city: 'Chennai', state: 'Tamil Nadu', pin: '600001' },
]

const AMENITIES_LIST = [
  { id: 'lift', label: 'Passenger Lift', icon: <MoveVertical size={18} aria-hidden="true" /> },
  { id: 'water', label: '24/7 Water Supply', icon: <Droplets size={18} aria-hidden="true" /> },
  { id: 'cctv', label: '24/7 CCTV Security', icon: <Video size={18} aria-hidden="true" /> },
  { id: 'backup', label: 'DG Power Backup', icon: <Zap size={18} aria-hidden="true" /> },
  { id: 'parking', label: 'Covered Parking', icon: <CarFront size={18} aria-hidden="true" /> },
  { id: 'security', label: 'Security Guard', icon: <ShieldCheck size={18} aria-hidden="true" /> },
  { id: 'wifi', label: 'Fiber Internet Ready', icon: <Wifi size={18} aria-hidden="true" /> },
  { id: 'solar', label: 'Solar Water Heater', icon: <Sun size={18} aria-hidden="true" /> },
  { id: 'gym', label: 'Gym & Fitness', icon: <Dumbbell size={18} aria-hidden="true" /> },
  { id: 'ev', label: 'EV Charging Point', icon: <PlugZap size={18} aria-hidden="true" /> },
]

const OCCUPATION_PRESETS = [
  'Software Engineer',
  'Doctor / Healthcare',
  'Business / Trader',
  'Student',
  'Government / PSU',
  'Finance & Banking',
  'Self Employed',
]

// ================================================
// ADD PROPERTY FORM (HIGH-END APP EXPERIENCE)
// ================================================

export function AddPropertyPage() {
  const navigate = useNavigate()
  const { success, error } = useToast()
  const [isLoading, setIsLoading] = useState(false)
  const [logo, setLogo] = useState<string | null>(null)
  const [orgWhatsappEnabled, setOrgWhatsappEnabled] = useState<boolean | null>(null)

  useEffect(() => {
    let active = true
    propertyApi.list()
      .then((res) => {
        if (!active) return
        if (typeof res.data?.org_whatsapp_enabled === 'boolean') {
          setOrgWhatsappEnabled(res.data.org_whatsapp_enabled)
        }
      })
      .catch(() => {})
    return () => { active = false }
  }, [])

  // Form State
  const [form, setForm] = useState({
    name: '',
    property_type: 'apartment',
    address: '',
    city: 'Hyderabad',
    state: 'Telangana',
    pincode: '500081',
    booking_contact_phone: '',
    whatsapp_preference: 'inherit' as 'inherit' | 'disabled',
    total_floors: 4,
    description: '',
  })

  // Selected Amenities
  const [selectedAmenities, setSelectedAmenities] = useState<string[]>([
    'water',
    'cctv',
    'lift',
    'parking',
  ])

  const [plans, setPlans] = useState<Record<string, InventoryPlan>>({})
  const [inventoryError, setInventoryError] = useState('')
  const plan = plans[form.property_type] ?? createInventoryPlan(form.property_type)

  function changePlan(next: InventoryPlan) {
    setPlans(current => ({ ...current, [form.property_type]: next }))
    setInventoryError('')
  }

  const [errors, setErrors] = useState<Record<string, string>>({})

  const toggleAmenity = (id: string) => {
    setSelectedAmenities((prev) =>
      prev.includes(id) ? prev.filter((a) => a !== id) : [...prev, id]
    )
  }

  const validate = () => {
    const e: Record<string, string> = {}
    if (!form.name.trim()) e.name = 'Property name is required'
    if (!form.address.trim()) e.address = 'Street address is required'
    if (!form.city.trim()) e.city = 'City is required'
    if (!form.state.trim()) e.state = 'State is required'
    if (!form.pincode.trim() || form.pincode.length < 6) e.pincode = 'Valid 6-digit Pincode required'
    if (form.total_floors < 1 || form.total_floors > 50) e.total_floors = 'Floors must be between 1 and 50'
    setErrors(e)
    return Object.keys(e).length === 0
  }

  const handleSubmit = async () => {
    if (!validate()) return
    let inventory
    try {
      inventory = toInventory(plan, form.total_floors, form.property_type)
    } catch (err) {
      setInventoryError(err instanceof Error ? err.message : 'Check the floor layout and prices.')
      document.getElementById('inventory-planner-title')?.scrollIntoView({ block: 'start' })
      return
    }
    setInventoryError('')
    setIsLoading(true)
    try {
      // Build description with amenities summary
      const amenitiesText = selectedAmenities.length
        ? `\nAmenities: ${selectedAmenities.join(', ')}`
        : ''
      const fullDesc = (form.description + amenitiesText).trim()

      const res = await propertyApi.create({
        name: form.name.trim(),
        property_type: form.property_type,
        address: form.address.trim(),
        city: form.city.trim(),
        state: form.state.trim(),
        pincode: form.pincode.trim(),
        booking_contact_phone: form.booking_contact_phone.trim() || undefined,
        whatsapp_preference: form.whatsapp_preference,
        ...(form.whatsapp_preference === 'disabled' ? { whatsapp_enabled: false } : {}),
        total_floors: form.total_floors,
        first_floor: plan.firstFloor,
        inventory,
        description: fullDesc || undefined,
        logo_image: logo,
      })

      const newPropertyId = res.data.data.id

      success(inventory.length ? 'Building and rental inventory created' : 'Building created')
      navigate(`/owner/properties/${newPropertyId}`)
    } catch (err) {
      error(getApiErrorMessage(err, 'Failed to add property'))
    } finally {
      setIsLoading(false)
    }
  }

  const set = (k: string, v: any) => {
    setForm((p) => ({ ...p, [k]: v }))
    setErrors((p) => ({ ...p, [k]: '' }))
  }

  return (
    <MobilePage
      role="owner"
      header={<MobileHeader title="Add New Property" showBack />}
      showBottomNav={false}
    >
      <div style={{ maxWidth: 740, margin: '0 auto', paddingBottom: '3rem' }}>
        {/* Hero Banner */}
        <div
          style={{
            background: 'linear-gradient(135deg, #14243a 0%, #27415c 100%)',
            borderRadius: '1.125rem',
            padding: '1.5rem',
            color: '#FFFFFF',
            marginBottom: '1.25rem',
            position: 'relative',
            overflow: 'hidden',
            boxShadow: '0 8px 24px -4px rgba(15, 23, 42, 0.25)',
            border: '1px solid rgba(255, 255, 255, 0.08)',
          }}
        >
          <div
            style={{
              position: 'absolute',
              top: -30,
              right: -30,
              width: 140,
              height: 140,
              borderRadius: '50%',
              background: 'radial-gradient(circle, rgba(59, 130, 246, 0.25) 0%, transparent 70%)',
              pointerEvents: 'none',
            }}
          />
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.875rem' }}>
            <div
              style={{
                width: 48,
                height: 48,
                borderRadius: '0.875rem',
                background: 'linear-gradient(135deg, #2563EB, #3B82F6)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                flexShrink: 0,
                boxShadow: '0 4px 14px rgba(37, 99, 235, 0.4)',
              }}
            >
              <Building2 size={24} color="#FFFFFF" />
            </div>
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                <h1 style={{ margin: 0, fontSize: '1.25rem', fontWeight: 800, color: '#FFFFFF' }}>
                  Property Registration
                </h1>
                <span
                  style={{
                    background: 'rgba(59, 130, 246, 0.2)',
                    border: '1px solid rgba(59, 130, 246, 0.4)',
                    color: '#93C5FD',
                    fontSize: '0.6875rem',
                    fontWeight: 700,
                    padding: '0.15rem 0.5rem',
                    borderRadius: '999px',
                  }}
                >
                  STEP-BY-STEP WIZARD
                </span>
              </div>
              <p style={{ margin: '0.25rem 0 0', fontSize: '0.8125rem', color: '#94A3B8' }}>
                Set up building specs, location, amenities, and auto-generate tenant units.
              </p>
            </div>
          </div>
        </div>

        <LogoUpload label="Building logo (optional)" value={logo} onChange={setLogo} />

        {/* Section 1: Property Type */}
        <div className="card" style={{ padding: '1.25rem', marginBottom: '1.25rem' }}>
          <label
            style={{
              display: 'block',
              fontSize: '0.8125rem',
              fontWeight: 800,
              color: 'rgb(var(--foreground))',
              textTransform: 'uppercase',
              letterSpacing: '0.04em',
              marginBottom: '0.75rem',
            }}
          >
            1. Select Property Type
          </label>
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))',
              gap: '0.625rem',
            }}
          >
            {PROPERTY_TYPES.map((type) => {
              const active = form.property_type === type.id
              return (
                <button
                  key={type.id}
                  type="button"
                  onClick={() => { set('property_type', type.id); setInventoryError('') }}
                  style={{
                    padding: '0.875rem 0.625rem',
                    borderRadius: '0.75rem',
                    border: active ? '2px solid #2563EB' : '1px solid #E2E8F0',
                    background: active ? '#EFF6FF' : '#F8FAFC',
                    cursor: 'pointer',
                    textAlign: 'center',
                    transition: 'all 0.15s ease',
                    boxShadow: active ? '0 4px 12px rgba(37, 99, 235, 0.15)' : 'none',
                  }}
                >
                  <span style={{ fontSize: '1.5rem', display: 'block', marginBottom: '0.25rem' }}>
                    {type.icon}
                  </span>
                  <span
                    style={{
                      fontSize: '0.8125rem',
                      fontWeight: 700,
                      color: active ? '#1D4ED8' : '#334155',
                      display: 'block',
                    }}
                  >
                    {type.label}
                  </span>
                </button>
              )
            })}
          </div>
        </div>

        {/* Section 2: Building Identity */}
        <div className="card" style={{ padding: '1.25rem', marginBottom: '1.25rem' }}>
          <label
            style={{
              display: 'block',
              fontSize: '0.8125rem',
              fontWeight: 800,
              color: 'rgb(var(--foreground))',
              textTransform: 'uppercase',
              letterSpacing: '0.04em',
              marginBottom: '0.875rem',
            }}
          >
            2. Property Identity & Basic Info
          </label>

          <FormField label="Property / Building Name *" id="prop-name" error={errors.name}>
            <div style={{ position: 'relative' }}>
              <Building2
                size={18}
                style={{
                  position: 'absolute',
                  left: 12,
                  top: '50%',
                  transform: 'translateY(-50%)',
                  color: '#94A3B8',
                }}
              />
              <input
                id="prop-name"
                type="text"
                className={`input ${errors.name ? 'input-error' : ''}`}
                style={{ paddingLeft: '2.5rem', height: 44, fontSize: '0.9375rem', fontWeight: 600 }}
                placeholder="e.g. Green Valley Residency, Palm Heights"
                value={form.name}
                onChange={(e) => set('name', e.target.value)}
              />
            </div>
          </FormField>

          {/* Quick Name Suffix Suggestions */}
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.375rem', flexWrap: 'wrap', marginTop: '-0.25rem', marginBottom: '1rem' }}>
            <span style={{ fontSize: '0.6875rem', color: 'rgb(var(--muted-foreground))', fontWeight: 600 }}>Suggestions:</span>
            {['Residency', 'Heights', 'Apartments', 'Enclave', 'Towers', 'Plaza', 'Villas'].map((suf) => (
              <button
                key={suf}
                type="button"
                onClick={() => {
                  const base = form.name.trim()
                  if (!base) set('name', `Skyline ${suf}`)
                  else if (!base.includes(suf)) set('name', `${base} ${suf}`)
                }}
                style={{
                  padding: '0.2rem 0.5rem',
                  fontSize: '0.6875rem',
                  borderRadius: '999px',
                  background: 'rgb(var(--secondary))',
                  border: '1px solid rgb(var(--border))',
                  color: '#475569',
                  cursor: 'pointer',
                  fontWeight: 600,
                }}
              >
                + {suf}
              </button>
            ))}
          </div>

          <FormField label="Full Street Address *" id="prop-address" error={errors.address}>
            <div style={{ position: 'relative' }}>
              <MapPin
                size={18}
                style={{
                  position: 'absolute',
                  left: 12,
                  top: 14,
                  color: '#94A3B8',
                }}
              />
              <textarea
                id="prop-address"
                className={`input ${errors.address ? 'input-error' : ''}`}
                rows={2}
                style={{ paddingLeft: '2.5rem', fontSize: '0.875rem', resize: 'none' }}
                placeholder="Plot No, Street, Landmark, Near Metro Station..."
                value={form.address}
                onChange={(e) => set('address', e.target.value)}
              />
            </div>
          </FormField>

          <FormField label="Public booking phone (optional)" id="prop-booking-phone">
            <input id="prop-booking-phone" className="input" type="tel" maxLength={30}
              value={form.booking_contact_phone} onChange={event => set('booking_contact_phone', event.target.value)}
              aria-describedby="prop-booking-phone-hint" />
            <p className="input-hint" id="prop-booking-phone-hint">Shown on this building’s booking page. Leave blank to use the owner’s account phone.</p>
          </FormField>

          <FormField label="WhatsApp alerts" id="prop-whatsapp-preference">
            <select
              id="prop-whatsapp-preference"
              className="input"
              value={form.whatsapp_preference}
              onChange={(event) =>
                setForm((current) => ({
                  ...current,
                  whatsapp_preference: event.target.value as 'inherit' | 'disabled',
                }))
              }
            >
              <option value="inherit">
                {orgWhatsappEnabled === false
                  ? 'Inherit from organization (currently disabled)'
                  : 'Inherit from organization (enabled)'}
              </option>
              <option value="disabled">Disable for this property (opt out)</option>
            </select>
            <p className="input-hint">
              {orgWhatsappEnabled === false
                ? 'Organization WhatsApp Alerts are disabled. Properties remain paused until enabled at the organization level.'
                : 'New properties automatically follow organization WhatsApp enablement unless you opt out here.'}
            </p>
          </FormField>

          {/* Quick Metro City Pills */}
          <div style={{ marginBottom: '0.875rem' }}>
            <span style={{ fontSize: '0.75rem', fontWeight: 700, color: 'rgb(var(--muted-foreground))', display: 'block', marginBottom: '0.375rem' }}>
              Quick Select Metro City:
            </span>
            <div style={{ display: 'flex', gap: '0.375rem', flexWrap: 'wrap' }}>
              {POPULAR_CITIES.map((c) => (
                <button
                  key={c.city}
                  type="button"
                  onClick={() => {
                    set('city', c.city)
                    set('state', c.state)
                    set('pincode', c.pin)
                  }}
                  style={{
                    padding: '0.3rem 0.625rem',
                    fontSize: '0.75rem',
                    borderRadius: '0.5rem',
                    background: form.city === c.city ? '#2563EB' : '#F1F5F9',
                    color: form.city === c.city ? '#FFFFFF' : '#334155',
                    border: form.city === c.city ? '1px solid #2563EB' : '1px solid #E2E8F0',
                    cursor: 'pointer',
                    fontWeight: 600,
                    transition: 'all 0.15s ease',
                  }}
                >
                  {c.city}
                </button>
              ))}
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: '0.75rem' }}>
            <FormField label="City *" id="prop-city" error={errors.city}>
              <input
                id="prop-city"
                type="text"
                className={`input ${errors.city ? 'input-error' : ''}`}
                value={form.city}
                onChange={(e) => set('city', e.target.value)}
              />
            </FormField>
            <FormField label="State *" id="prop-state" error={errors.state}>
              <input
                id="prop-state"
                type="text"
                className={`input ${errors.state ? 'input-error' : ''}`}
                value={form.state}
                onChange={(e) => set('state', e.target.value)}
              />
            </FormField>
            <FormField label="Pincode (6 digits) *" id="prop-pincode" error={errors.pincode}>
              <input
                id="prop-pincode"
                type="text"
                inputMode="numeric"
                maxLength={6}
                className={`input ${errors.pincode ? 'input-error' : ''}`}
                value={form.pincode}
                onChange={(e) => set('pincode', e.target.value.replace(/\D/g, ''))}
              />
            </FormField>
          </div>
        </div>

        <div className="card" style={{ padding: '1.25rem', marginBottom: '1.25rem' }}>
          <FormField label="Property notes (optional)" id="prop-desc">
            <textarea
              id="prop-desc"
              className="input"
              rows={2}
              value={form.description}
              onChange={event => set('description', event.target.value)}
            />
          </FormField>
        </div>

        {/* Section 4: Amenities & Highlights */}
        <div className="card" style={{ padding: '1.25rem', marginBottom: '1.25rem' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '0.875rem' }}>
            <label
              style={{
                fontSize: '0.8125rem',
                fontWeight: 800,
                color: 'rgb(var(--foreground))',
                textTransform: 'uppercase',
                letterSpacing: '0.04em',
                margin: 0,
              }}
            >
              4. Amenities & Facilities ({selectedAmenities.length} selected)
            </label>
            <button
              type="button"
              onClick={() =>
                setSelectedAmenities(
                  selectedAmenities.length === AMENITIES_LIST.length
                    ? []
                    : AMENITIES_LIST.map((a) => a.id)
                )
              }
              style={{
                background: 'none',
                border: 'none',
                color: 'rgb(var(--info-foreground))',
                fontSize: '0.75rem',
                fontWeight: 700,
                cursor: 'pointer',
              }}
            >
              {selectedAmenities.length === AMENITIES_LIST.length ? 'Deselect All' : 'Select All'}
            </button>
          </div>

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))',
              gap: '0.625rem',
            }}
          >
            {AMENITIES_LIST.map((amenity) => {
              const checked = selectedAmenities.includes(amenity.id)
              return (
                <button
                  key={amenity.id}
                  type="button"
                  onClick={() => toggleAmenity(amenity.id)}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '0.5rem',
                    padding: '0.625rem 0.75rem',
                    borderRadius: '0.625rem',
                    border: checked ? '1.5px solid #2563EB' : '1px solid #E2E8F0',
                    background: checked ? '#EFF6FF' : '#F8FAFC',
                    cursor: 'pointer',
                    textAlign: 'left',
                    transition: 'all 0.15s ease',
                  }}
                >
                  <span style={{ fontSize: '1.125rem' }}>{amenity.icon}</span>
                  <span
                    style={{
                      fontSize: '0.75rem',
                      fontWeight: checked ? 700 : 500,
                      color: checked ? '#1E40AF' : '#334155',
                      flex: 1,
                    }}
                  >
                    {amenity.label}
                  </span>
                  {checked && <Check size={14} color="#2563EB" strokeWidth={3} />}
                </button>
              )
            })}
          </div>
        </div>

        <BuildingFloorPlanner key={form.property_type} plan={plan} propertyType={form.property_type}
          floorCount={form.total_floors} onChange={changePlan}
          onFloorCountChange={count => { set('total_floors', count); setInventoryError('') }}
          errorMessage={inventoryError} />

        {/* Action Button */}
        <div style={{ position: 'sticky', bottom: '1rem', zIndex: 10 }}>
          <button
            type="button"
            className="btn btn-primary btn-full btn-lg"
            disabled={isLoading}
            onClick={handleSubmit}
            style={{
              height: 52,
              borderRadius: '0.875rem',
              fontSize: '1rem',
              fontWeight: 800,
              boxShadow: '0 8px 20px -2px rgba(37, 99, 235, 0.4)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '0.625rem',
            }}
          >
            {isLoading ? (
              <>
                <div className="spinner" style={{ width: 20, height: 20, borderWidth: 2 }} />
                <span>Saving building…</span>
              </>
            ) : (
              <>
                <Building2 size={20} />
                <span>{plan.enabled ? 'Create building and inventory' : 'Create building'}</span>
              </>
            )}
          </button>
        </div>
      </div>
    </MobilePage>
  )
}

// ================================================
// ADD TENANT FORM (HIGH-END APP EXPERIENCE)
// ================================================

export function AddTenantPage() {
  const navigate = useNavigate()
  const bookingState = useLocation().state as { bookingApplicant?: BookingApplicant; bookingAssignment?: BookingAssignment } | null
  const applicant = bookingState?.bookingApplicant
  const booking = bookingState?.bookingAssignment
  const [assignment, setAssignment] = useState<AssignmentDraft>(() => ({
    enabled: false, propertyId: booking?.propertyId ?? '', unit: null,
    moveIn: booking?.moveIn ?? indiaToday(), dueDay: '5',
  }))
  const { success } = useToast()
  const [isLoading, setIsLoading] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [bookingSpace, setBookingSpace] = useState<Unit | null>(null)
  const [bookingError, setBookingError] = useState('')
  const [bookingRefresh, setBookingRefresh] = useState(0)
  const [loginDetails, setLoginDetails] = useState<(TenantCredentials & { tenantId: string }) | null>(null)

  const [form, setForm] = useState({
    full_name: applicant?.full_name ?? '',
    phone: applicant?.phone ?? '',
    email: applicant?.email ?? '',
    occupation: applicant?.occupation ?? '',
    permanent_address: applicant?.permanent_address ?? '',
    emergency_contact_name: '',
    emergency_contact_phone: '',
    id_type: 'Aadhaar',
    id_number: '',
    notes: '',
    create_portal_access: !applicant,
    portal_password: '',
  })

  const [errors, setErrors] = useState<Record<string, string>>({})
  const bookedUnitId = booking?.unitId
  const bookedPropertyId = booking?.propertyId
  const bookingId = booking?.id

  useEffect(() => {
    if (!bookedUnitId) return
    const controller = new AbortController()
    unitApi.get(bookedUnitId, controller.signal).then(({ data }) => {
      if (controller.signal.aborted) return
      const unit: Unit = data.data
      if (unit.property_id !== bookedPropertyId || unit.booking_request_id !== bookingId || unit.transfer_reserved ||
          !['vacant', 'occupied'].includes(unit.status)) {
        setBookingError('The booking hold changed or expired. Open Room bookings to review it.')
        return
      }
      setBookingSpace(unit)
    }).catch(err => {
      if (!controller.signal.aborted) setBookingError(getApiErrorMessage(err, 'Could not check the booked room.'))
    })
    return () => controller.abort()
  }, [bookedUnitId, bookedPropertyId, bookingId, bookingRefresh])

  const selectedUnit = booking ? (bookingSpace?.status === 'vacant' ? bookingSpace : null) : assignment.unit
  const assignNow = booking ? !!selectedUnit : assignment.enabled

  const validate = () => {
    const e: Record<string, string> = {}
    if (form.full_name.trim().length < 2) e.full_name = 'Enter a tenant name with at least 2 characters.'
    if (!form.phone.trim() || form.phone.replace(/\D/g, '').length < 10) {
      e.phone = 'Valid 10-digit mobile number required'
    }
    if (form.email.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email.trim())) e.email = 'Enter a valid email address'
    if (form.create_portal_access && !isValidTemporaryPassword(form.portal_password)) {
      e.portal_password = 'Use at least 8 characters and at most 72 UTF-8 bytes'
    }
    if (assignNow) {
      const dueDay = Number(assignment.dueDay)
      if (!selectedUnit || selectedUnit.property_id !== assignment.propertyId) {
        e.assignment = 'Choose an available flat, room, or bed.'
      } else if (!assignment.moveIn) {
        e.assignment = 'Enter the move-in date.'
      } else if (!Number.isInteger(dueDay) || dueDay < 1 || dueDay > 28) {
        e.assignment = 'Choose a rent due day from 1 to 28.'
      } else if (booking && assignment.moveIn < booking.moveIn) {
        e.assignment = 'Choose the requested booking date or a later date.'
      }
    }
    setErrors(e)
    setSaveError(Object.values(e)[0] ?? '')
    return Object.keys(e).length === 0
  }

  const handleSubmit = async () => {
    if (isLoading || loginDetails || (booking && !bookingSpace)) return
    if (!validate()) return
    setIsLoading(true)
    try {
      const res = await tenantApi.create({
        full_name: form.full_name.trim(),
        phone: form.phone.trim(),
        email: form.email.trim() || undefined,
        occupation: form.occupation.trim() || undefined,
        permanent_address: form.permanent_address.trim() || undefined,
        emergency_contact_name: form.emergency_contact_name.trim() || undefined,
        emergency_contact_phone: form.emergency_contact_phone.trim() || undefined,
        id_type: form.id_type || undefined,
        id_number: form.id_number.trim() || undefined,
        notes: form.notes.trim() || undefined,
        create_portal_access: form.create_portal_access,
        portal_password: form.create_portal_access ? form.portal_password : undefined,
        booking_id: booking?.id,
        assignment: assignNow && selectedUnit ? {
          property_id: selectedUnit.property_id, unit_id: selectedUnit.id,
          joining_date: assignment.moveIn, rent_due_day: Number(assignment.dueDay),
          expected_charges: assignmentCharges(selectedUnit),
        } : undefined,
      })

      const { id, portal_login_id, portal_link_key, unit_id, booking_deferred } = res.data.data
      success(booking_deferred ? 'Tenant saved. Room assignment is pending.' : unit_id ? 'Tenant registered and space assigned' : 'Tenant registered')
      if (portal_login_id) {
        setLoginDetails({ tenantId: id, loginId: portal_login_id, password: form.portal_password, linkKey: portal_link_key })
        setForm(current => ({ ...current, portal_password: '' }))
      } else {
        navigate(`/owner/tenants/${id}`)
      }
    } catch (err) {
      setSaveError(getApiErrorMessage(err, 'Could not save the tenant. Please try again.'))
    } finally {
      setIsLoading(false)
    }
  }

  const set = (k: string, v: any) => {
    setForm((p) => ({ ...p, [k]: v }))
    setErrors((p) => ({ ...p, [k]: '' }))
  }

  return (
    <MobilePage
      role="owner"
      header={<MobileHeader title="Register Resident" showBack />}
      showBottomNav={false}
    >
      <div style={{ maxWidth: 740, margin: '0 auto', paddingBottom: '3rem' }}>
        {/* Hero Banner */}
        <div
          style={{
            background: 'linear-gradient(135deg, #064E3B 0%, #065F46 100%)',
            borderRadius: '1.125rem',
            padding: '1.5rem',
            color: '#FFFFFF',
            marginBottom: '1.25rem',
            position: 'relative',
            overflow: 'hidden',
            boxShadow: '0 8px 24px -4px rgba(6, 78, 59, 0.25)',
            border: '1px solid rgba(255, 255, 255, 0.1)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.875rem' }}>
            <div
              style={{
                width: 48,
                height: 48,
                borderRadius: '0.875rem',
                background: 'linear-gradient(135deg, #10B981, #059669)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                flexShrink: 0,
                boxShadow: '0 4px 14px rgba(16, 185, 129, 0.4)',
              }}
            >
              <User size={24} color="#FFFFFF" />
            </div>
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                <h1 style={{ margin: 0, fontSize: '1.25rem', fontWeight: 800, color: '#FFFFFF' }}>
                  Resident Onboarding
                </h1>
                <span
                  style={{
                    background: 'rgba(16, 185, 129, 0.25)',
                    border: '1px solid rgba(16, 185, 129, 0.5)',
                    color: '#A7F3D0',
                    fontSize: '0.6875rem',
                    fontWeight: 700,
                    padding: '0.15rem 0.5rem',
                    borderRadius: '999px',
                  }}
                >
                  DIGITAL KYC & ACCESS
                </span>
              </div>
              <p style={{ margin: '0.25rem 0 0', fontSize: '0.8125rem', color: '#D1FAE5' }}>
                Register personal contact details, ID verification, and generate app login credentials.
              </p>
            </div>
          </div>
        </div>

        {/* Section 1: Personal & Contact Details */}
        <div className="card" style={{ padding: '1.25rem', marginBottom: '1.25rem' }}>
          <label
            style={{
              display: 'block',
              fontSize: '0.8125rem',
              fontWeight: 800,
              color: 'rgb(var(--foreground))',
              textTransform: 'uppercase',
              letterSpacing: '0.04em',
              marginBottom: '0.875rem',
            }}
          >
            1. Personal & Contact Information
          </label>

          <FormField label="Tenant Full Name *" id="tenant-name" error={errors.full_name}>
            <div style={{ position: 'relative' }}>
              <User
                size={18}
                style={{
                  position: 'absolute',
                  left: 12,
                  top: '50%',
                  transform: 'translateY(-50%)',
                  color: '#94A3B8',
                }}
              />
              <input
                id="tenant-name"
                type="text"
                className={`input ${errors.full_name ? 'input-error' : ''}`}
                style={{ paddingLeft: '2.5rem', height: 44, fontSize: '0.9375rem', fontWeight: 600 }}
                placeholder="e.g. Rajeev Adithya, Priya Sharma"
                value={form.full_name}
                onChange={(e) => set('full_name', e.target.value)}
              />
            </div>
          </FormField>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '0.75rem' }}>
            <FormField label="Mobile Phone Number *" id="tenant-phone" error={errors.phone}>
              <div style={{ position: 'relative' }}>
                <Phone
                  size={18}
                  style={{
                    position: 'absolute',
                    left: 12,
                    top: '50%',
                    transform: 'translateY(-50%)',
                    color: '#94A3B8',
                  }}
                />
                <input
                  id="tenant-phone"
                  type="tel"
                  inputMode="tel"
                  className={`input ${errors.phone ? 'input-error' : ''}`}
                  style={{ paddingLeft: '2.5rem', height: 44, fontWeight: 600 }}
                  placeholder="+91 98765 43210"
                  value={form.phone}
                  readOnly={!!booking}
                  onChange={(e) => set('phone', e.target.value)}
                />
              </div>
            </FormField>

            <FormField label="Email address (optional)" id="tenant-email" error={errors.email}>
              <div style={{ position: 'relative' }}>
                <Mail
                  size={18}
                  style={{
                    position: 'absolute',
                    left: 12,
                    top: '50%',
                    transform: 'translateY(-50%)',
                    color: '#94A3B8',
                  }}
                />
                <input
                  id="tenant-email"
                  type="email"
                  inputMode="email"
                  className="input"
                  style={{ paddingLeft: '2.5rem', height: 44 }}
                  placeholder="resident@example.com"
                  value={form.email}
                  onChange={(e) => set('email', e.target.value)}
                />
              </div>
            </FormField>
          </div>

          {/* Occupation Selection */}
          <div style={{ marginTop: '0.5rem' }}>
            <label style={{ display: 'block', fontSize: '0.75rem', fontWeight: 700, color: '#475569', marginBottom: '0.375rem' }}>
              Occupation / Profession
            </label>
            <div style={{ display: 'flex', gap: '0.375rem', flexWrap: 'wrap', marginBottom: '0.5rem' }}>
              {OCCUPATION_PRESETS.map((occ) => (
                <button
                  key={occ}
                  type="button"
                  onClick={() => set('occupation', occ)}
                  style={{
                    padding: '0.25rem 0.625rem',
                    fontSize: '0.75rem',
                    borderRadius: '999px',
                    background: form.occupation === occ ? '#059669' : '#F1F5F9',
                    color: form.occupation === occ ? '#FFFFFF' : '#334155',
                    border: form.occupation === occ ? '1px solid #059669' : '1px solid #E2E8F0',
                    cursor: 'pointer',
                    fontWeight: 600,
                  }}
                >
                  {occ}
                </button>
              ))}
            </div>
            <input
              type="text"
              className="input"
              placeholder="Or type custom occupation..."
              value={form.occupation}
              onChange={(e) => set('occupation', e.target.value)}
              style={{ height: 38, fontSize: '0.8125rem' }}
            />
          </div>
        </div>

        {/* Section 2: Identification & Verification */}
        <div className="card" style={{ padding: '1.25rem', marginBottom: '1.25rem' }}>
          <label
            style={{
              display: 'block',
              fontSize: '0.8125rem',
              fontWeight: 800,
              color: 'rgb(var(--foreground))',
              textTransform: 'uppercase',
              letterSpacing: '0.04em',
              marginBottom: '0.875rem',
            }}
          >
            2. ID Verification & Emergency Contact
          </label>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '0.75rem' }}>
            <div>
              <label style={{ display: 'block', fontSize: '0.75rem', fontWeight: 700, color: '#475569', marginBottom: '0.375rem' }}>
                ID Proof Document
              </label>
              <select
                className="input"
                value={form.id_type}
                onChange={(e) => set('id_type', e.target.value)}
                style={{ height: 42, fontWeight: 600 }}
              >
                <option value="Aadhaar">Aadhaar Card (UIDAI)</option>
                <option value="PAN">PAN Card</option>
                <option value="Passport">Passport</option>
                <option value="Driving License">Driving License</option>
                <option value="Voter ID">Voter ID</option>
              </select>
            </div>

            <FormField label="ID Document Number" id="id-num">
              <div style={{ position: 'relative' }}>
                <ShieldCheck
                  size={18}
                  style={{
                    position: 'absolute',
                    left: 12,
                    top: '50%',
                    transform: 'translateY(-50%)',
                    color: '#94A3B8',
                  }}
                />
                <input
                  id="id-num"
                  type="text"
                  className="input"
                  style={{ paddingLeft: '2.5rem', height: 42 }}
                  placeholder="e.g. 1234 5678 9012"
                  value={form.id_number}
                  onChange={(e) => set('id_number', e.target.value)}
                />
              </div>
            </FormField>
          </div>

          <FormField label="Permanent Home Address (optional)" id="tenant-perm-addr">
            <textarea
              id="tenant-perm-addr"
              className="input"
              rows={2}
              style={{ fontSize: '0.875rem', resize: 'none' }}
              placeholder="Permanent home town address..."
              value={form.permanent_address}
              onChange={(e) => set('permanent_address', e.target.value)}
            />
          </FormField>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '0.75rem' }}>
            <FormField label="Emergency Contact Name" id="emg-name">
              <input
                id="emg-name"
                type="text"
                className="input"
                placeholder="Parent / Spouse / Relative"
                value={form.emergency_contact_name}
                onChange={(e) => set('emergency_contact_name', e.target.value)}
              />
            </FormField>

            <FormField label="Emergency Phone" id="emg-phone">
              <input
                id="emg-phone"
                type="tel"
                inputMode="tel"
                className="input"
                placeholder="+91 98765 00000"
                value={form.emergency_contact_phone}
                onChange={(e) => set('emergency_contact_phone', e.target.value)}
              />
            </FormField>
          </div>
        </div>

        {booking ? (
          <section className="tenant-assign card" aria-labelledby="booked-room-title">
            <div className="tenant-assign-header">
              <span className="tenant-assign-icon"><BedDouble size={22} aria-hidden="true" /></span>
              <div>
                <h2 id="booked-room-title">Booked space</h2>
                <p>{bookingSpace && <>{bookingSpace.property_name} · {unitSpaceLabel(bookingSpace)} · </>}Requested move-in {bookingDate(booking.moveIn)}</p>
              </div>
            </div>
            {bookingError ? <p role="alert">{bookingError}</p> : !bookingSpace ? (
              <p role="status">Checking the booking hold…</p>
            ) : bookingSpace.status === 'occupied' ? (
              <p>You can save the tenant and their portal access now. After recording the current tenant’s move-out, use Assign booked room in Room bookings.</p>
            ) : (
              <>
                <div className="tenant-assign-grid">
                  <label className="tenant-assign-field">
                    <span>Move-in date</span>
                    <input type="date" min={booking.moveIn} value={assignment.moveIn} disabled={isLoading}
                      onChange={event => setAssignment(current => ({ ...current, moveIn: event.target.value }))} />
                  </label>
                  <label className="tenant-assign-field">
                    <span>Rent due day</span>
                    <input type="number" inputMode="numeric" min={1} max={28} value={assignment.dueDay} disabled={isLoading}
                      onChange={event => setAssignment(current => ({ ...current, dueDay: event.target.value }))} />
                  </label>
                </div>
                <dl className="tenant-assign-charges">
                  <div><dt>Monthly rent</dt><dd>{bookingAmount.format(bookingSpace.monthly_rent)}</dd></div>
                  <div><dt>Security deposit</dt><dd>{bookingAmount.format(bookingSpace.security_deposit ?? 0)}</dd></div>
                  <div><dt>Monthly maintenance</dt><dd>{bookingAmount.format(bookingSpace.maintenance_charge ?? 0)}</dd></div>
                </dl>
              </>
            )}
            {(bookingSpace || bookingError) && <div className="tenant-assign-retry">
              <button type="button" className="btn btn-secondary btn-sm" disabled={isLoading} onClick={() => {
                setBookingSpace(null)
                setBookingError('')
                setSaveError('')
                setBookingRefresh(value => value + 1)
              }}>Refresh booked space</button>
            </div>}
          </section>
        ) : <TenantAssignmentFields draft={assignment} onChange={setAssignment}
          error={errors.assignment} saving={isLoading} />}

        {/* Digital Resident Portal Access */}
        <div
          className="card"
          style={{
            padding: '1.25rem',
            marginBottom: '1.5rem',
            border: form.create_portal_access ? '1.5px solid #10B981' : '1px solid #E2E8F0',
            background: form.create_portal_access ? '#F0FDF4' : '#FFFFFF',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'flex-start',
              justifyContent: 'space-between',
              gap: '1rem',
              marginBottom: form.create_portal_access ? '1.25rem' : 0,
            }}
          >
            <div style={{ display: 'flex', gap: '0.75rem' }}>
              <div
                style={{
                  width: 40,
                  height: 40,
                  borderRadius: '0.625rem',
                  background: 'linear-gradient(135deg, #10B981, #059669)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  color: '#FFFFFF',
                  flexShrink: 0,
                }}
              >
                <Key size={20} />
              </div>
              <div>
                <p style={{ margin: 0, fontWeight: 800, fontSize: '0.9375rem', color: 'rgb(var(--foreground))' }}>
                  Tenant portal access
                </p>
                <p style={{ margin: '0.15rem 0 0', fontSize: '0.75rem', color: '#475569' }}>
                  Create a sign-in ID and temporary password for the tenant.
                </p>
              </div>
            </div>
            <label style={{ display: 'inline-flex', alignItems: 'center', cursor: 'pointer' }}>
              <input
                type="checkbox"
                aria-label="Enable tenant portal access"
                checked={form.create_portal_access}
                onChange={(e) => set('create_portal_access', e.target.checked)}
                style={{ width: 22, height: 22, accentColor: '#10B981', cursor: 'pointer' }}
              />
            </label>
          </div>

          {form.create_portal_access && (
            <div className="account-form">
              <TemporaryPasswordField
                id="portal-pwd"
                value={form.portal_password}
                onChange={value => set('portal_password', value)}
                error={errors.portal_password}
              />
              <p className="account-note">
                {form.email.trim() ? 'The tenant will sign in with their email address.' : 'The tenant can sign in with their phone number, including the country code if entered.'}
                {' '}You can copy the sign-in ID and temporary password after saving.
              </p>
            </div>
          )}
        </div>

        {/* Section 4: Internal Landlord Notes */}
        <div className="card" style={{ padding: '1.25rem', marginBottom: '1.5rem' }}>
          <FormField label="Private Landlord Notes (optional)" id="tenant-notes">
            <textarea
              id="tenant-notes"
              className="input"
              rows={2}
              style={{ fontSize: '0.875rem', resize: 'none' }}
              placeholder="e.g. Has 2-wheeler, works from home, recommended by owner friend..."
              value={form.notes}
              onChange={(e) => set('notes', e.target.value)}
            />
          </FormField>
        </div>

        {/* Action Button */}
        <div>
          {saveError && <p className="account-error mb-3" role="alert">{saveError}</p>}
          <button
            type="button"
            className="btn btn-primary btn-full btn-lg"
            disabled={isLoading || !!loginDetails || (!!booking && !bookingSpace)}
            onClick={handleSubmit}
            style={{
              height: 52,
              borderRadius: '0.875rem',
              fontSize: '1rem',
              fontWeight: 800,
              background: 'linear-gradient(135deg, #059669 0%, #10B981 100%)',
              borderColor: '#059669',
              boxShadow: '0 8px 20px -2px rgba(16, 185, 129, 0.4)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '0.625rem',
            }}
          >
            {isLoading ? (
              <>
                <div className="spinner" style={{ width: 20, height: 20, borderWidth: 2 }} />
                <span>Registering Resident...</span>
              </>
            ) : (
              <>
                <User size={20} />
                <span>Save & Onboard Resident</span>
              </>
            )}
          </button>
        </div>
      </div>
      {loginDetails && (
        <TenantCredentialsDialog credentials={loginDetails} onClose={() => {
          navigate(`/owner/tenants/${loginDetails.tenantId}`)
        }} />
      )}
    </MobilePage>
  )
}

// ================================================
// OWNER MORE PAGE (POLISHED APP-STORE / MATERIAL 3 STYLE)
// ================================================

export function OwnerMorePage() {
  const navigate = useNavigate()
  const { user, logout } = useAuth()

  const sections = [
    {
      title: 'Financial & Leasing',
      items: [
        { label: 'Payment Records & Ledgers', icon: <CreditCard size={18} aria-hidden="true" />, to: '/owner/payments', desc: 'Track UPI, cash, & online rent collections' },
        { label: 'Rental Agreements & e-Signs', icon: <FileText size={18} aria-hidden="true" />, to: '/owner/agreements', desc: 'View digital lease terms & validity' },
        { label: 'Operational Expenses', icon: <BarChart3 size={18} aria-hidden="true" />, to: '/owner/expenses', desc: 'Log repairs, electricity & contractor bills' },
        { label: 'Generate Monthly Rent', icon: <Zap size={18} aria-hidden="true" />, to: '/owner/rent/generate', desc: 'Batch invoice generator for all occupied flats' },
      ],
    },
    {
      title: 'Operations & Communication',
      items: [
        { label: 'Email & Mail SMTP Gateway', icon: <Mail size={18} aria-hidden="true" />, to: '/owner/smtp', desc: 'Configure custom relay & email residents' },
        { label: 'Building Maintenance Requests', icon: <Wrench size={18} aria-hidden="true" />, to: '/owner/maintenance', desc: 'Review active tickets & assign technicians' },
        { label: 'Property & Tenant Documents', icon: <Folder size={18} aria-hidden="true" />, to: '/owner/documents', desc: 'Store title deeds, tax receipts & ID proofs' },
        { label: 'Notice & Announcements', icon: <Megaphone size={18} aria-hidden="true" />, to: '/owner/announcements', desc: 'Broadcast circulars to all residents' },
      ],
    },
    {
      title: 'Analytics & Account',
      items: [
        { label: 'Reports & Revenue Analytics', icon: <TrendingUp size={18} aria-hidden="true" />, to: '/owner/reports', desc: 'Export monthly profit/loss & occupancy' },
        { label: 'WhatsApp delivery history', icon: <Bell size={18} aria-hidden="true" />, to: '/owner/whatsapp', desc: 'Review queued notifications, failures and delivery outcomes' },
        { label: 'Notifications Center', icon: <Bell size={18} aria-hidden="true" />, to: '/owner/notifications', desc: 'System alerts & payment receipts' },
        { label: 'Organization Settings', icon: <Settings size={18} aria-hidden="true" />, to: '/owner/settings', desc: 'Business profile, branding & policies' },
        { label: 'My Owner Profile', icon: <UserRound size={18} aria-hidden="true" />, to: '/owner/profile', desc: 'Account credentials & contact info' },
      ],
    },
  ]

  return (
    <MobilePage role="owner" header={<MobileHeader title="Owner Portal Menu" />}>
      <div style={{ maxWidth: 640, margin: '0 auto', paddingBottom: '2.5rem' }}>
        {/* Profile Card Header */}
        <div
          className="card"
          style={{
            padding: '1.25rem',
            marginBottom: '1.25rem',
            background: 'linear-gradient(135deg, #14243a 0%, #27415c 100%)',
            color: '#FFFFFF',
            borderRadius: '1rem',
            boxShadow: '0 8px 24px -4px rgba(15, 23, 42, 0.3)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '1rem' }}>
            <div
              style={{
                width: 52,
                height: 52,
                borderRadius: '50%',
                background: 'linear-gradient(135deg, #2563EB, #60A5FA)',
                color: '#FFFFFF',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                fontSize: '1.25rem',
                fontWeight: 800,
                boxShadow: '0 4px 12px rgba(37, 99, 235, 0.4)',
                border: '2px solid rgba(255, 255, 255, 0.2)',
              }}
            >
              {user?.full_name?.substring(0, 2).toUpperCase() || 'PH'}
            </div>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                <h2 style={{ margin: 0, fontSize: '1.125rem', fontWeight: 800, color: '#FFFFFF', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                  {user?.full_name}
                </h2>
                <span
                  style={{
                    background: 'rgba(37, 99, 235, 0.3)',
                    border: '1px solid rgba(59, 130, 246, 0.5)',
                    color: '#93C5FD',
                    fontSize: '0.625rem',
                    fontWeight: 800,
                    padding: '0.125rem 0.375rem',
                    borderRadius: '999px',
                  }}
                >
                  LANDLORD
                </span>
              </div>
              <p style={{ margin: '0.2rem 0 0', fontSize: '0.75rem', color: '#94A3B8' }}>
                {user?.organization_name || user?.email}
              </p>
            </div>
          </div>
        </div>

        {/* Menu Sections */}
        {sections.map((sec) => (
          <div key={sec.title} style={{ marginBottom: '1.25rem' }}>
            <p
              style={{
                fontWeight: 800,
                fontSize: '0.6875rem',
                color: 'rgb(var(--muted-foreground))',
                textTransform: 'uppercase',
                letterSpacing: '0.06em',
                marginBottom: '0.5rem',
                paddingLeft: '0.25rem',
              }}
            >
              {sec.title}
            </p>
            <div className="card" style={{ overflow: 'hidden', padding: 0, borderRadius: '0.875rem' }}>
              {sec.items.map((item, i) => (
                <button
                  key={item.label}
                  onClick={() => navigate(item.to)}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '0.875rem',
                    padding: '0.875rem 1rem',
                    width: '100%',
                    background: 'none',
                    border: 'none',
                    borderBottom: i < sec.items.length - 1 ? '1px solid rgb(var(--border))' : 'none',
                    cursor: 'pointer',
                    textAlign: 'left',
                    transition: 'background 0.15s ease',
                  }}
                  onMouseEnter={(e) => (e.currentTarget.style.background = 'rgb(var(--muted))')}
                  onMouseLeave={(e) => (e.currentTarget.style.background = 'none')}
                >
                  <div
                    style={{
                      width: 36,
                      height: 36,
                      borderRadius: '0.625rem',
                      background: 'rgb(var(--secondary))',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      fontSize: '1.125rem',
                      flexShrink: 0,
                    }}
                  >
                    {item.icon}
                  </div>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <p style={{ margin: 0, fontWeight: 700, fontSize: '0.875rem', color: 'rgb(var(--foreground))' }}>
                      {item.label}
                    </p>
                    <p style={{ margin: '0.1rem 0 0', fontSize: '0.6875rem', color: 'rgb(var(--muted-foreground))', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                      {item.desc}
                    </p>
                  </div>
                  <ChevronRight size={18} color="#94A3B8" />
                </button>
              ))}
            </div>
          </div>
        ))}

        {/* Logout Button */}
        <button
          className="btn btn-danger btn-full btn-lg"
          onClick={async () => {
            await logout()
            navigate('/login')
          }}
          style={{
            height: 48,
            borderRadius: '0.75rem',
            fontWeight: 700,
            marginTop: '0.5rem',
          }}
        >
          Sign Out of Owner Account
        </button>
      </div>
    </MobilePage>
  )
}

// ================================================
// REUSABLE FORM FIELD
// ================================================

function FormField({
  label,
  id,
  children,
  error,
}: {
  label: string
  id: string
  children: React.ReactNode
  error?: string
}) {
  return (
    <div className="form-group" style={{ marginBottom: '1rem' }}>
      <label
        className="input-label"
        htmlFor={id}
        style={{
          display: 'block',
          fontSize: '0.8125rem',
          fontWeight: 700,
          color: 'rgb(var(--foreground))',
          marginBottom: '0.375rem',
        }}
      >
        {label}
      </label>
      {children}
      {error && (
        <p
          className="input-hint input-hint-error"
          style={{
            margin: '0.25rem 0 0',
            fontSize: '0.75rem',
            color: '#DC2626',
            fontWeight: 600,
          }}
        >
          {error}
        </p>
      )}
    </div>
  )
}
