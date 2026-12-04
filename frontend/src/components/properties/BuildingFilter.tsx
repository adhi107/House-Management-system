import * as Select from '@radix-ui/react-select'
import { Building2, Check, ChevronDown, ChevronUp } from 'lucide-react'
import type { Property } from '../../types'

const ALL_BUILDINGS = 'all-buildings'

export function BuildingFilter({ value, onChange, properties, id }: {
  value: string
  onChange: (id: string) => void
  properties: Pick<Property, 'id' | 'name'>[]
  id?: string
}) {
  return (
    <Select.Root value={value || ALL_BUILDINGS} onValueChange={id => onChange(id === ALL_BUILDINGS ? '' : id)}>
      <Select.Trigger className="building-filter" id={id} aria-label="Filter by building">
        <Building2 size={17} aria-hidden="true" />
        <span className="building-filter-value"><Select.Value placeholder="All buildings" /></span>
        <Select.Icon asChild><ChevronDown size={16} aria-hidden="true" /></Select.Icon>
      </Select.Trigger>
      <Select.Portal>
        <Select.Content className="building-filter-menu" position="popper" align="start" sideOffset={6} collisionPadding={12}>
          <Select.ScrollUpButton className="building-filter-scroll"><ChevronUp size={16} aria-hidden="true" /></Select.ScrollUpButton>
          <Select.Viewport className="building-filter-options">
            {[{ id: ALL_BUILDINGS, name: 'All buildings' }, ...properties].map(building => (
              <Select.Item className="building-filter-option" key={building.id} value={building.id}>
                <Select.ItemText>{building.name}</Select.ItemText>
                <Select.ItemIndicator><Check size={16} aria-hidden="true" /></Select.ItemIndicator>
              </Select.Item>
            ))}
          </Select.Viewport>
          <Select.ScrollDownButton className="building-filter-scroll"><ChevronDown size={16} aria-hidden="true" /></Select.ScrollDownButton>
        </Select.Content>
      </Select.Portal>
    </Select.Root>
  )
}
