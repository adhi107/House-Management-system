import { useEffect, useRef, useState, type FormEvent } from 'react'
import * as Select from '@radix-ui/react-select'
import { ArrowLeft, ArrowRight, Building2, CalendarDays, Check, CheckCircle2, ChevronDown, DoorOpen, MapPin, Phone } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { getApiErrorMessage } from '../../api/client'
import { bookingAmount, bookingDate, roomBookingsApi, type BookingBuilding, type RoomListing, type SharedRoomAvailability } from '../../api/roomBookings'
import { sharingLabel, unitSpaceLabel } from '../../components/units/SharingSelect'
import { PortalBrandMark } from '../../components/branding/PortalBrandMark'
import './BookRoomPage.css'

export default function BookRoomPage() {
  const [params] = useSearchParams()
  const owner = params.get('owner') ?? undefined
  const signIn = owner ? `/login?owner=${encodeURIComponent(owner)}` : '/login'
  const [buildings, setBuildings] = useState<BookingBuilding[]>([])
  const [buildingId, setBuildingId] = useState('')
  const [rooms, setRooms] = useState<RoomListing[]>([])
  const [sharedRooms, setSharedRooms] = useState<SharedRoomAvailability[]>([])
  const [sharingFilter, setSharingFilter] = useState("all")
  const [today, setToday] = useState('')
  const [filterDate, setFilterDate] = useState('')
  const [selected, setSelected] = useState<RoomListing | null>(null)
  const [moveIn, setMoveIn] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [submitError, setSubmitError] = useState('')
  const [confirmation, setConfirmation] = useState<{ id: string; move_in_date: string } | null>(null)
  const requestKey = useRef('')
  const formHeading = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError('')
    roomBookingsApi.rooms(owner, controller.signal).then(({ data }) => {
      setToday(data.today)
      setRooms(data.data)
      setSharedRooms(data.shared_rooms || [])
      setBuildings(data.buildings)
      setBuildingId(current => data.buildings.some(building => building.id === current) ? current : (data.buildings.length === 1 ? data.buildings[0].id : ''))
    }).catch(err => {
      if (!controller.signal.aborted) setError(getApiErrorMessage(err, 'Could not load available rooms.'))
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false)
    })
    return () => controller.abort()
  }, [owner, refresh])

  useEffect(() => {
    if (selected) {
      formHeading.current?.focus()
      formHeading.current?.scrollIntoView({ block: 'start' })
    }
  }, [selected])

  const building = buildings.find(item => item.id === buildingId)
  const buildingRooms = rooms.filter(room => room.property_id === buildingId)
  const buildingGroups = sharedRooms.filter(group => group.property_id === buildingId)
  const sharingOptions = [...new Set(buildingGroups.map(group => group.sharing_capacity))].sort((a, b) => a - b)
  const hasWholeUnits = buildingRooms.some(room => !room.room_group_id)
  const showSharing = !!building && !loading && !error && sharingOptions.length > 0
  const filterIsAvailable = sharingFilter === 'whole'
    ? hasWholeUnits
    : sharingOptions.some(capacity => String(capacity) === sharingFilter)
  const roomType = showSharing && filterIsAvailable ? sharingFilter : 'all'

  const visibleRooms = buildingRooms.filter(room => !filterDate || room.available_on <= filterDate)
  const wholeUnits = roomType === 'all' || roomType === 'whole' ? visibleRooms.filter(room => !room.room_group_id) : []
  const groups = buildingGroups.filter(group => roomType === 'all' || String(group.sharing_capacity) === roomType)

  function selectRoom(room: RoomListing) {
    setSubmitError('')
    requestKey.current = crypto.randomUUID()
    setMoveIn(filterDate && filterDate >= room.available_on ? filterDate : room.available_on)
    setSelected(room)
  }

  async function requestRoom(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!selected || submitting) return
    const form = new FormData(event.currentTarget)
    const value = (key: string) => String(form.get(key) ?? '').trim()
    setSubmitting(true)
    setSubmitError('')
    try {
      const { data } = await roomBookingsApi.request({
        request_key: requestKey.current, unit_id: selected.id, quote: selected.quote, move_in_date: moveIn, owner,
        full_name: value('full_name'), phone: value('phone'), email: value('email') || undefined,
        occupation: value('occupation') || undefined, permanent_address: value('permanent_address') || undefined,
      })
      setConfirmation(data)
      requestAnimationFrame(() => document.getElementById('booking-confirmation')?.focus())
    } catch (err) {
      setSubmitError(getApiErrorMessage(err, 'Could not place the hold. Please try again.'))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="booking-screen">
      <header className="booking-header">
        <div className="booking-wrap">
          <PortalBrandMark />
          <Link className="booking-back" to={signIn}><ArrowLeft size={16} aria-hidden="true" /> Sign in</Link>
        </div>
      </header>
      <div className="booking-wrap booking-content">
        <h1>Book my room</h1>
        {confirmation && selected ? (
          <section className="booking-panel booking-confirmation">
            <CheckCircle2 size={30} aria-hidden="true" />
            <h2 tabIndex={-1} id="booking-confirmation">Room held for you</h2>
            <p>{selected.property_name} · {roomLabel(selected)}</p>
            <p>Requested move-in {bookingDate(confirmation.move_in_date)}</p>
            <OwnerContact building={building} />
            <p>The owner has been notified. Your hold lasts 24 hours while the owner reviews your request. The owner will contact you to confirm the move-in and arrange portal access.</p>
            <p className="booking-reference">Reference {confirmation.id}</p>
            <Link className="booking-button" to={signIn}>Back to sign in <ArrowRight size={16} aria-hidden="true" /></Link>
          </section>
        ) : selected ? (
          <section className="booking-panel booking-request">
            <button type="button" className="booking-back" disabled={submitting} onClick={() => { setSelected(null); setRefresh(value => value + 1) }}>
              <ArrowLeft size={16} aria-hidden="true" /> Back to rooms
            </button>
            <h2 ref={formHeading} tabIndex={-1}>{roomLabel(selected)}</h2>
            <p>{selected.property_name} · {selected.expected ? 'Expected from' : 'Available from'} {bookingDate(selected.available_on)}</p>
            <OwnerContact building={building} />
            <RoomPrices room={selected} />
            <form onSubmit={requestRoom} className="booking-form">
              <div className="booking-fields">
                <label>Move-in date<input type="date" required min={selected.available_on} value={moveIn} onChange={e => setMoveIn(e.target.value)} /></label>
                <label>Full name<input name="full_name" required minLength={2} maxLength={100} autoComplete="name" /></label>
                <label>Mobile number<input name="phone" type="tel" minLength={10} maxLength={30} required autoComplete="tel" /></label>
                <label>Email (optional)<input name="email" type="email" maxLength={254} autoComplete="email" /></label>
                <label>Occupation (optional)<input name="occupation" maxLength={100} /></label>
                <label>Permanent address (optional)<input name="permanent_address" maxLength={500} autoComplete="street-address" /></label>
              </div>
              <p>Your details go to this building’s owner. The room is held for 24 hours pending review. No payment is taken here.</p>
              {submitError && <p className="booking-error" role="alert">{submitError}</p>}
              <button className="booking-button" type="submit" disabled={submitting}>
                {submitting ? 'Placing hold…' : 'Request and hold room'} <ArrowRight size={16} aria-hidden="true" />
              </button>
            </form>
          </section>
        ) : (
          <>
            <div className={showSharing ? "booking-panel booking-filters booking-filters--sharing" : "booking-panel booking-filters"}>
              <div className="booking-building-field">
                <label htmlFor="booking-building">Building</label>
                <Select.Root disabled={loading || !!error || buildings.length === 0} value={buildingId} onValueChange={id => { setBuildingId(id); setSharingFilter("all") }}>
                  <Select.Trigger id="booking-building" className="booking-building-trigger">
                    <Building2 size={17} aria-hidden="true" />
                    <span className="booking-building-value"><Select.Value placeholder="Choose a building" /></span>
                    <Select.Icon asChild><ChevronDown size={16} aria-hidden="true" /></Select.Icon>
                  </Select.Trigger>
                  <Select.Portal>
                    <Select.Content className="booking-building-menu" position="popper" align="start" sideOffset={5} collisionPadding={12}>
                      <Select.Viewport className="booking-building-options">
                        {buildings.map(item => (
                          <Select.Item value={item.id} key={item.id} className="booking-building-option" aria-describedby={`booking-address-${item.id}`}>
                            <span className="booking-option-text">
                              <Select.ItemText>{item.name}</Select.ItemText>
                              <span id={`booking-address-${item.id}`} className="booking-option-address">{[item.address, item.city, item.state, item.pincode].filter(Boolean).join(', ')}</span>
                            </span>
                            <Select.ItemIndicator><Check size={17} aria-hidden="true" /></Select.ItemIndicator>
                          </Select.Item>
                        ))}
                      </Select.Viewport>
                    </Select.Content>
                  </Select.Portal>
                </Select.Root>
              </div>
              <label>Preferred move-in date
                <input type="date" min={today || undefined} value={filterDate} onChange={e => setFilterDate(e.target.value)} />
              </label>
              {showSharing && (
                <label>Sharing
                  <select value={roomType} onChange={event => setSharingFilter(event.target.value)}>
                    <option value="all">All room types</option>
                    {hasWholeUnits && <option value="whole">Whole unit</option>}
                    {sharingOptions.map(capacity => <option value={capacity} key={capacity}>{sharingLabel(capacity)}</option>)}
                  </select>
                </label>
              )}
              {building && <div className="booking-building-info">
                {building.address && <p className="booking-address"><MapPin size={16} aria-hidden="true" /> {[building.address, building.city, building.state, building.pincode].filter(Boolean).join(", ")}</p>}
                <OwnerContact building={building} />
              </div>}
            </div>
            {loading ? <p role="status">Checking availability…</p> : error ? (
              <div className="booking-panel"><p className="booking-error" role="alert">{error}</p><button className="booking-button" onClick={() => setRefresh(value => value + 1)}>Try again</button></div>
            ) : !building ? (
              <p className="booking-panel booking-empty"><Building2 aria-hidden="true" />{buildings.length ? 'Choose a building to see its rooms.' : 'No buildings are currently available for booking.'}</p>
            ) : wholeUnits.length === 0 && groups.length === 0 ? (
              <div className="booking-panel booking-empty"><CalendarDays aria-hidden="true" /><div>No rooms match your filters at {building.name}{filterDate ? ` by ${bookingDate(filterDate)}` : ''}.{filterDate && <button className="booking-back" onClick={() => setFilterDate('')}>Show all dates</button>}</div></div>
            ) : (
              <section aria-label={`Rooms at ${building.name}`} className="booking-grid">
                {wholeUnits.map(room => (
                  <article className="booking-panel booking-room" key={room.id}>
                    <div className="booking-room-head"><span><DoorOpen size={20} aria-hidden="true" /></span><strong className={room.expected ? 'booking-future' : 'booking-now'}>{room.expected ? 'Expected availability' : 'Available now'}</strong></div>
                    <h2>Flat {room.unit_number}</h2>
                    <p><MapPin size={15} aria-hidden="true" /> {[room.property_name, room.unit_type, room.floor_number === 0 ? 'Ground floor' : room.floor_number == null ? '' : `Floor ${room.floor_number}`].filter(Boolean).join(' · ')}</p>
                    <p><CalendarDays size={15} aria-hidden="true" /> {room.expected ? 'Expected from' : 'Available from'} {bookingDate(room.available_on)}</p>
                    <RoomPrices room={room} />
                    <button type="button" className="booking-button" onClick={() => selectRoom(room)}>Select flat <ArrowRight size={16} aria-hidden="true" /></button>
                  </article>
                ))}
                {groups.map(group => (
                  <article className="booking-panel booking-room" key={group.id}>
                    <div className="booking-room-head">
                      <span><DoorOpen size={20} aria-hidden="true" /></span>
                      <strong className={group.available_beds ? 'booking-now' : 'booking-future'}>{sharingLabel(group.sharing_capacity)}</strong>
                    </div>
                    <h2>Room {group.room_number}</h2>
                    <p><MapPin size={15} aria-hidden="true" /> {building.name} · {floorLabel(group.floor_number)}</p>
                    <p>{group.occupied_beds}/{group.sharing_capacity} occupied · {group.available_beds} available now{group.held_beds ? ` · ${group.held_beds} held` : ''}</p>
                    {group.expected_beds > 0 && <p>{group.expected_beds} expected after move-out</p>}
                    {visibleRooms.filter(room => room.room_group_id === group.id).map(room => (
                      <section className="booking-bed" key={room.id} aria-label={`Bed ${room.bed_number}`}>
                        <strong>Bed {room.bed_number}</strong>
                        <p><CalendarDays size={15} aria-hidden="true" /> {room.expected ? 'Expected from' : 'Available from'} {bookingDate(room.available_on)}</p>
                        <RoomPrices room={room} />
                        <button type="button" className="booking-button" onClick={() => selectRoom(room)}>Select bed {room.bed_number} <ArrowRight size={16} aria-hidden="true" /></button>
                      </section>
                    ))}
                    {!visibleRooms.some(room => room.room_group_id === group.id) && <p>{filterDate ? 'No beds available by the selected date.' : 'No beds currently open for booking.'}</p>}
                  </article>
                ))}
              </section>
            )}
          </>
        )}
      </div>
    </main>
  )
}

function floorLabel(floor: number | null) {
  return floor === 0 ? 'Ground floor' : floor == null ? 'Floor not listed' : `Floor ${floor}`
}

function roomLabel(room: RoomListing) {
  return unitSpaceLabel({
    unit_number: room.unit_number, room_number: room.room_number ?? undefined, bed_number: room.bed_number ?? undefined,
  })
}

function OwnerContact({ building }: { building?: BookingBuilding }) {
  if (!building) return null
  const phone = building.owner_phone
  return phone ? (
    <a className="booking-contact" href={`tel:${phone.replace(/[^+\d]/g, '')}`}>
      <Phone size={16} aria-hidden="true" /> Contact owner · {phone}
    </a>
  ) : <p className="booking-no-contact">Owner phone unavailable</p>
}

function monthlyTotal(room: RoomListing) {
  return (Math.round(room.monthly_rent * 100) + Math.round(room.maintenance_charge * 100)) / 100
}

function RoomPrices({ room }: { room: RoomListing }) {
  return (
    <dl className="booking-prices">
      <div><dt>{room.room_group_id ? "Monthly rent per bed" : "Monthly rent"}</dt><dd>{bookingAmount.format(room.monthly_rent)}</dd></div>
      <div><dt>Deposit / advance</dt><dd>{bookingAmount.format(room.security_deposit)}</dd></div>
      <div><dt>Monthly maintenance</dt><dd>{bookingAmount.format(room.maintenance_charge)}</dd></div>
      <div className="booking-price-total"><dt>Total per month</dt><dd>{bookingAmount.format(monthlyTotal(room))}</dd></div>
    </dl>
  )
}
