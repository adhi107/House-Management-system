import { isSharedProperty } from '../units/SharingSelect'

export const MAX_SPACES_PER_FLOOR = 12

export const BED_LAYOUTS = ['Room', 'AC Room', 'Non-AC Room', 'Ensuite Room', 'Dormitory Room']
const RESIDENTIAL_LAYOUTS = ['1RK', 'Studio', '1BHK', '2BHK', '3BHK', '4BHK', '5BHK', '6BHK', 'Duplex', 'Penthouse']
const COMMERCIAL_LAYOUTS = ['Office', 'Shop', 'Retail Unit', 'Showroom', 'Warehouse', 'Clinic', 'Co-working Suite']

export interface Charges {
  monthly_rent: string
  security_deposit: string
  maintenance_charge: string
}

export interface SpaceSetup {
  sharing: number
  layout: string
  charges: Charges
}

export type SpaceOverride = Omit<Partial<SpaceSetup>, "charges"> & {
  charges?: Partial<Charges>
  number?: string
  bedPricing?: Record<number, Partial<Charges>>
}

interface FloorOverride {
  count?: number
  spaces: Record<number, SpaceOverride>
}

export interface InventoryPlan {
  enabled: boolean
  firstFloor: 0 | 1
  defaultCount: number
  defaults: SpaceSetup
  floors: Record<number, FloorOverride>
}

export const CHARGE_FIELDS = [
  ['monthly_rent', 'Monthly rent'],
  ['security_deposit', 'Security deposit'],
  ['maintenance_charge', 'Monthly maintenance'],
] as const

export function availableLayouts(propertyType: string, sharing: number) {
  if (sharing) return BED_LAYOUTS
  if (propertyType === 'commercial') return COMMERCIAL_LAYOUTS
  if (propertyType === 'independent' || propertyType === 'villa') {
    return [propertyType === 'villa' ? 'Villa' : 'House', ...RESIDENTIAL_LAYOUTS]
  }
  if (isSharedProperty(propertyType)) return ['Private Suite', ...RESIDENTIAL_LAYOUTS]
  if (propertyType === 'other') return [...RESIDENTIAL_LAYOUTS, ...COMMERCIAL_LAYOUTS, 'Other']
  return RESIDENTIAL_LAYOUTS
}

export function createInventoryPlan(propertyType: string): InventoryPlan {
  const sharing = propertyType === 'hostel' ? 4 : isSharedProperty(propertyType) ? 2 : 0
  const wholeDefault = propertyType === 'villa' || propertyType === 'independent' || propertyType === 'commercial'
    ? availableLayouts(propertyType, 0)[0]
    : '2BHK'
  return {
    enabled: true,
    firstFloor: 1,
    defaultCount: propertyType === 'villa' || propertyType === 'independent' ? 1 : 2,
    defaults: {
      sharing, layout: sharing ? (propertyType === 'hostel' ? 'Dormitory Room' : 'Room') : wholeDefault,
      charges: { monthly_rent: '', security_deposit: '0', maintenance_charge: '0' },
    },
    floors: {},
  }
}

export function floorName(floor: number) {
  return floor === 0 ? 'Ground floor' : `Floor ${floor}`
}

export function plannedFloors(plan: InventoryPlan, floorCount: number, propertyType: string) {
  return Array.from({ length: floorCount }, (_, index) => {
    const floor = index + plan.firstFloor
    const override = plan.floors[floor]
    const spaces = Array.from({ length: override?.count ?? plan.defaultCount }, (_, i) => {
      const slot = i + 1
      const custom = override?.spaces[slot]
      const setup = { ...plan.defaults, ...custom, charges: { ...plan.defaults.charges, ...custom?.charges } }
      const layouts = availableLayouts(propertyType, setup.sharing)
      return {
        ...setup,
        layout: layouts.includes(setup.layout) ? setup.layout : layouts[0],
        slot,
        number: custom?.number ?? `${floor === 0 ? 'G' : floor}${String(slot).padStart(2, '0')}`,
        bedPricing: setup.sharing ? custom?.bedPricing : undefined,
      }
    })
    return { floor, spaces }
  })
}

function readCharges(charges: Charges, where: string) {
  const parsed = {} as Record<keyof Charges, number>
  for (const [key, label] of CHARGE_FIELDS) {
    const value = charges[key].trim()
    if (!/^(?:\d+(?:\.\d{0,2})?|\.\d{1,2})$/.test(value) || !Number.isFinite(Number(value))) {
      throw new Error(`${where}. Enter a valid ${label.toLowerCase()} with up to two decimal places.`)
    }
    parsed[key] = Number(value)
  }
  return parsed
}

export function toInventory(plan: InventoryPlan, floorCount: number, propertyType: string) {
  if (!plan.enabled) return []
  const numbers = new Set<string>()
  const inventory = plannedFloors(plan, floorCount, propertyType).flatMap(({ floor, spaces }) =>
    spaces.map(space => {
      const number = space.number.trim()
      const where = `${floorName(floor)} · ${number || `space ${space.slot}`}`
      if (!number || number.length > 20) throw new Error(`${where}. Use a room number between 1 and 20 characters.`)
      const identifiers = [number]
      if (space.sharing) {
        for (let bed = 1; bed <= space.sharing; bed++) identifiers.push(`${number}/B${bed}`)
      }
      for (const identifier of identifiers) {
        const key = identifier.toLowerCase()
        if (numbers.has(key)) throw new Error(`${where}. This room or unit number is already used in the plan.`)
        numbers.add(key)
      }
      return {
        unit_number: number,
        floor_number: floor,
        unit_type: space.layout,
        sharing_capacity: space.sharing || undefined,
        ...readCharges(space.charges, where),
        bed_pricing: space.bedPricing && Array.from({ length: space.sharing }, (_, index) =>
          readCharges({ ...space.charges, ...space.bedPricing?.[index + 1] }, `${where} · Bed ${index + 1}`),
        ),
      }
    }),
  )
  if (!inventory.length) throw new Error('Add at least one room or unit, or turn off inventory setup to save the building by itself.')
  return inventory
}

export function inventoryCounts(plan: InventoryPlan, floorCount: number, propertyType: string) {
  const spaces = plan.enabled ? plannedFloors(plan, floorCount, propertyType).flatMap(floor => floor.spaces) : []
  return {
    rooms: spaces.filter(space => space.sharing > 0).length,
    whole: spaces.filter(space => !space.sharing).length,
    beds: spaces.reduce((sum, space) => sum + space.sharing, 0),
  }
}
