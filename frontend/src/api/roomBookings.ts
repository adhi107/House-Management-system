import { api } from './client'

export interface BookingBuilding {
  id: string
  name: string
  property_type?: string | null
  owner_phone?: string | null
  address?: string | null
  state?: string | null
  city?: string | null
  pincode?: string | null
}

export interface RoomListing {
  id: string
  property_id: string
  property_name: string
  unit_number: string
  room_group_id?: string | null
  room_number?: string | null
  bed_number?: number | null
  sharing_capacity?: number | null
  floor_number: number | null
  unit_type?: string | null
  available_on: string
  expected: boolean
  monthly_rent: number
  maintenance_charge: number
  security_deposit: number
  quote: string
}

export interface BookingApplicant {
  full_name: string
  phone: string
  email?: string | null
  occupation?: string | null
  permanent_address?: string | null
}

export interface BookingSummary {
  room_number?: string
  bed_number?: number
  id: string
  property_name: string
  unit_number: string
  full_name: string
  move_in_date: string
}

export interface OwnerRoomRequest extends BookingSummary, BookingApplicant {
  property_id: string
  unit_id: string
  onboarded_tenant_id?: string
  status: 'pending' | 'confirmed' | 'released' | 'expired' | 'assigned'
  available_on: string
  expected: boolean
  hold_until: string
  created_at: string
  monthly_rent: number
  maintenance_charge: number
  security_deposit: number
}

export interface SharedRoomAvailability {
  id: string
  room_number: string
  property_id: string
  floor_number: number | null
  sharing_capacity: number
  occupied_beds: number
  available_beds: number
  held_beds: number
  expected_beds: number
}

type Catalogue = { today: string; buildings: BookingBuilding[]; data: RoomListing[]; shared_rooms: SharedRoomAvailability[] }

export const roomBookingsApi = {
  rooms: (owner: string | undefined, signal?: AbortSignal) =>
    api.get<Catalogue>('/room-bookings/rooms', { params: { owner }, signal }),
  request: (data: BookingApplicant & { request_key: string; unit_id: string; quote: string; move_in_date: string; owner?: string }) =>
    api.post<{ id: string; move_in_date: string }>('/room-bookings/requests', data),
  ownerRequests: (page: number, signal?: AbortSignal, request_id?: string) =>
    api.get<{ data: OwnerRoomRequest[]; has_next: boolean }>('/room-bookings/requests', { params: { page, request_id }, signal }),
  review: (id: string, action: 'confirm' | 'release') =>
    api.put(`/room-bookings/requests/${id}`, { action }),
}

export function bookingDate(day: string) {
  return new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeZone: 'UTC' }).format(new Date(`${day}T00:00:00Z`))
}

export function bookingTimestamp(value: string) {
  return new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata' }).format(new Date(value))
}

export const bookingAmount = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: 0, maximumFractionDigits: 2 })
