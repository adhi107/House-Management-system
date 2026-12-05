import { useState, type ReactNode } from 'react'
import * as Select from '@radix-ui/react-select'
import { BedDouble, Building2, Check, ChevronDown, Layers, RotateCcw } from 'lucide-react'
import {
  availableLayouts, CHARGE_FIELDS, floorName, inventoryCounts, MAX_SPACES_PER_FLOOR, plannedFloors,
  type Charges, type InventoryPlan, type SpaceOverride, type SpaceSetup,
} from './inventoryPlan'
import { sharingLabel } from '../units/SharingSelect'
import './BuildingFloorPlanner.css'

interface Props {
  plan: InventoryPlan
  onChange: (plan: InventoryPlan) => void
  propertyType: string
  floorCount: number
  onFloorCountChange: (count: number) => void
  errorMessage?: string
}

export function BuildingFloorPlanner({ plan, onChange, propertyType, floorCount, onFloorCountChange, errorMessage }: Props) {
  const [openFloor, setOpenFloor] = useState<number | null>(null)
  const floors = plannedFloors(plan, floorCount, propertyType)
  const counts = inventoryCounts(plan, floorCount, propertyType)

  function updateFloor(floor: number, count: number) {
    onChange({ ...plan, floors: { ...plan.floors, [floor]: { ...plan.floors[floor], spaces: plan.floors[floor]?.spaces ?? {}, count } } })
  }

  function updateSpace(floor: number, slot: number, patch: SpaceOverride) {
    const current = plan.floors[floor]
    onChange({
      ...plan,
      floors: {
        ...plan.floors,
        [floor]: { ...current, spaces: { ...current?.spaces, [slot]: { ...current?.spaces[slot], ...patch } } },
      },
    })
  }

  function resetFloor(floor: number) {
    const nextFloors = { ...plan.floors }
    delete nextFloors[floor]
    onChange({ ...plan, floors: nextFloors })
  }

  return (
    <section className="floor-planner" aria-labelledby="inventory-planner-title">
      <div className="floor-planner-header">
        <span className="floor-planner-icon"><Layers size={22} aria-hidden="true" /></span>
        <div className="floor-planner-header-text">
          <h2 id="inventory-planner-title">Floor and room planner</h2>
          <p>Set a default layout, then adjust individual floors, rooms, and beds.</p>
        </div>
        <label className="floor-planner-toggle">
          <input type="checkbox" checked={plan.enabled} onChange={event => onChange({ ...plan, enabled: event.target.checked })} />
          <span>Set up inventory</span>
        </label>
      </div>

      <div className="floor-planner-dimensions">
        <CountField label="Number of floors" value={floorCount} onChange={onFloorCountChange} limit={50} />
        <label className="floor-planner-toggle">
          <input type="checkbox" checked={plan.firstFloor === 0} onChange={event => onChange({ ...plan, firstFloor: event.target.checked ? 0 : 1 })} />
          Start at ground floor (0)
        </label>
      </div>
      {errorMessage && <p className="floor-planner-error" role="alert">{errorMessage}</p>}

      {plan.enabled && (
        <>
          <div className="floor-planner-defaults">
            <div className="floor-planner-heading">
              <div><h3>Building defaults</h3><p>New rooms and units start with these settings.</p></div>
            </div>
            <div className="floor-planner-controls">
              <CountField label="Rooms or units per floor" value={plan.defaultCount} onChange={defaultCount => onChange({ ...plan, defaultCount })} />
              <LayoutFields setup={plan.defaults} propertyType={propertyType} label="Default" onChange={patch => onChange({ ...plan, defaults: { ...plan.defaults, ...patch } })} />
            </div>
            <ChargeFields charges={plan.defaults.charges} label={plan.defaults.sharing ? 'Default charges per bed' : 'Default charges per unit'} onChange={(key, value) => onChange({ ...plan, defaults: { ...plan.defaults, charges: { ...plan.defaults.charges, [key]: value } } })} />
          </div>

          <div className="floor-planner-overview">
            <div><strong>{counts.whole}</strong><span>Whole units</span></div>
            <div><strong>{counts.rooms}</strong><span>Bed-based rooms</span></div>
            <div><strong>{counts.beds}</strong><span>Rentable beds</span></div>
          </div>

          <div className="floor-planner-floors">
            <div className="floor-planner-heading"><div><h3>Floor layouts</h3><p>Use zero spaces to keep a floor out of rental inventory.</p></div></div>
            {floors.map(({ floor, spaces }) => {
              const open = openFloor === floor
              const beds = spaces.reduce((sum, space) => sum + space.sharing, 0)
              return (
                <div className="floor-planner-floor" key={floor}>
                  <button className="floor-planner-floor-trigger" type="button" aria-expanded={open} aria-controls={`inventory-floor-${floor}`} onClick={() => setOpenFloor(open ? null : floor)}>
                    <span><strong>{floorName(floor)}</strong><small>{spaces.length ? `${spaces.length} ${spaces.length === 1 ? 'space' : 'spaces'}${beds ? ` · ${beds} beds` : ''}` : 'No rental spaces'}</small></span>
                    <span className="floor-planner-floor-state">{plan.floors[floor] ? 'Custom' : 'Defaults'} <ChevronDown size={16} aria-hidden="true" /></span>
                  </button>
                  {open && (
                    <div className="floor-planner-floor-body" id={`inventory-floor-${floor}`}>
                      <div className="floor-planner-heading">
                        <CountField label={`Spaces on ${floorName(floor).toLowerCase()}`} value={spaces.length} onChange={count => updateFloor(floor, count)} allowZero />
                        {plan.floors[floor] && <button type="button" className="btn btn-secondary btn-sm" onClick={() => resetFloor(floor)}><RotateCcw size={15} aria-hidden="true" /> Use defaults</button>}
                      </div>
                      {spaces.map(space => {
                        const custom = plan.floors[floor]?.spaces[space.slot]
                        const label = `${floorName(floor)} · Space ${space.slot}`
                        return (
                          <details className="floor-planner-space" key={space.slot}>
                            <summary><strong>{space.number || `Space ${space.slot}`}</strong><span>{space.layout}{space.sharing ? ` · ${sharingLabel(space.sharing)}` : ''}</span></summary>
                            <div className="floor-planner-space-body">
                              <label className="floor-planner-field">
                                <span>Room or unit number</span>
                                <input type="text" value={space.number} maxLength={20} onChange={event => updateSpace(floor, space.slot, { number: event.target.value })} />
                              </label>
                              <LayoutFields label={label} setup={space} propertyType={propertyType} onChange={patch => updateSpace(floor, space.slot, patch)} />
                              <ChargeFields charges={space.charges} label={space.sharing ? 'Room charges per bed' : 'Unit charges'} onChange={(key, value) => updateSpace(floor, space.slot, { charges: { ...custom?.charges, [key]: value } })} />
                              {space.sharing > 0 && (
                                <>
                                  <label className="floor-planner-toggle">
                                    <input type="checkbox" checked={!!space.bedPricing} onChange={event => updateSpace(floor, space.slot, { bedPricing: event.target.checked ? {} : undefined })} />
                                    Set prices for individual beds
                                  </label>
                                  {space.bedPricing && Array.from({ length: space.sharing }, (_, index) => {
                                    const bed = index + 1
                                    return <ChargeFields key={bed} label={`Bed ${bed} charges`} charges={{ ...space.charges, ...space.bedPricing?.[bed] }}
                                      onChange={(key, value) => updateSpace(floor, space.slot, {
                                        bedPricing: { ...space.bedPricing, [bed]: { ...space.bedPricing?.[bed], [key]: value } },
                                      })} />
                                  })}
                                </>
                              )}
                            </div>
                          </details>
                        )
                      })}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        </>
      )}
    </section>
  )
}

function LayoutFields({ setup, propertyType, label, onChange }: {
  setup: SpaceSetup
  propertyType: string
  label: string
  onChange: (patch: Partial<SpaceSetup>) => void
}) {
  const options = availableLayouts(propertyType, setup.sharing)
  function chooseSharing(sharing: number) {
    const layouts = availableLayouts(propertyType, sharing)
    onChange({ sharing, layout: layouts.includes(setup.layout) ? setup.layout : layouts[0] })
  }

  return (
    <div className="floor-planner-layout">
      <div className="floor-planner-modes" role="group" aria-label={`${label} rental setup`}>
        <button type="button" aria-pressed={setup.sharing === 0} onClick={() => chooseSharing(0)}><Building2 size={16} aria-hidden="true" /> Whole unit</button>
        <button type="button" aria-pressed={setup.sharing > 0} onClick={() => chooseSharing(setup.sharing || 1)}><BedDouble size={16} aria-hidden="true" /> Rent by bed</button>
      </div>
      {setup.sharing > 0 && (
        <div className="floor-planner-capacities" role="group" aria-label={`${label} beds per room`}>
          {[1, 2, 3, 4, 5].map(count => (
            <button type="button" key={count} aria-pressed={setup.sharing === count} aria-label={sharingLabel(count)} onClick={() => chooseSharing(count)}>
              {count === 1 ? 'Private' : `${count} beds`}
            </button>
          ))}
        </div>
      )}
      <Picker label={setup.sharing ? 'Room type' : 'Unit layout'} accessibleLabel={`${label} layout`} value={setup.layout} values={options} onChange={layout => onChange({ layout })} />
    </div>
  )
}

function CountField({ label, value, onChange, allowZero = false, limit = MAX_SPACES_PER_FLOOR }: {
  label: string
  value: number
  onChange: (value: number) => void
  allowZero?: boolean
  limit?: number
}) {
  const options = Array.from({ length: limit + (allowZero ? 1 : 0) }, (_, i) => String(i + (allowZero ? 0 : 1)))
  return <Picker label={label} value={String(value)} values={options} onChange={next => onChange(Number(next))} render={option => option === '0' ? '0 · No rentals' : option} />
}

function Picker({ label, accessibleLabel, value, values, onChange, render = option => option }: {
  label: string
  accessibleLabel?: string
  value: string
  values: string[]
  onChange: (value: string) => void
  render?: (value: string) => ReactNode
}) {
  return (
    <div className="floor-planner-field">
      <span>{label}</span>
      <Select.Root value={value} onValueChange={onChange}>
        <Select.Trigger className="floor-planner-select" aria-label={accessibleLabel ?? label}>
          <span><Select.Value /></span>
          <Select.Icon asChild><ChevronDown size={16} aria-hidden="true" /></Select.Icon>
        </Select.Trigger>
        <Select.Portal>
          <Select.Content className="floor-planner-menu" position="popper" align="start" sideOffset={5} collisionPadding={10}>
            <Select.Viewport>
              {values.map(option => (
                <Select.Item value={option} key={option} className="floor-planner-option">
                  <Select.ItemText>{render(option)}</Select.ItemText>
                  <Select.ItemIndicator><Check aria-hidden="true" size={16} /></Select.ItemIndicator>
                </Select.Item>
              ))}
            </Select.Viewport>
          </Select.Content>
        </Select.Portal>
      </Select.Root>
    </div>
  )
}

function ChargeFields({ charges, label, onChange }: {
  charges: Charges
  label: string
  onChange: (key: keyof Charges, value: string) => void
}) {
  return (
    <fieldset className="floor-planner-prices">
      <legend>{label}</legend>
      <div>
        {CHARGE_FIELDS.map(([key, title]) => (
          <label className="floor-planner-field" key={key}>
            <span>{title} (₹)</span>
            <input type="text" inputMode="decimal" placeholder="0" value={charges[key]} onChange={event => onChange(key, event.target.value)} />
          </label>
        ))}
      </div>
    </fieldset>
  )
}
