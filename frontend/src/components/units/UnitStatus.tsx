import type { CSSProperties } from 'react'
import type { Unit } from '../../types'
import { StatusBadge } from '../ui'
import './UnitStatus.css'

const STATUS_TONES = {
  occupied: 'success',
  vacant: 'danger',
  maintenance: 'warning',
  reserved: 'info',
} as const

export function unitStatusColors(status: Unit['status']) {
  const tone = status === 'inactive' ? undefined : STATUS_TONES[status]
  return {
    background: tone ? `rgb(var(--${tone}-light))` : 'rgb(var(--muted))',
    foreground: tone ? `rgb(var(--${tone}-foreground))` : 'rgb(var(--muted-foreground))',
    border: tone ? `rgb(var(--${tone}) / 0.35)` : 'rgb(var(--border))',
    accent: tone ? `rgb(var(--${tone}))` : 'rgb(var(--muted-foreground))',
  }
}

export function UnitStatusBadge({ status }: { status: Unit['status'] }) {
  const { background, foreground, border } = unitStatusColors(status)

  return (
    <span
      className="unit-status-tone"
      style={{ '--unit-state-light': background, '--unit-state-text': foreground, '--unit-state-border': border } as CSSProperties}
    >
      <StatusBadge status={status} className="unit-status-badge" />
    </span>
  )
}
