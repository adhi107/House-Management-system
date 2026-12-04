import { Building2 } from 'lucide-react'
import type { PortalBrand } from '../../types'

export function PortalBrandMark({ brand, className = '' }: { brand?: PortalBrand | null; className?: string }) {
  return (
    <div className={`portal-brand ${className}`}>
      <span className="portal-brand-logo" aria-hidden="true">
        {brand?.logo_image ? <img src={brand.logo_image} alt="" /> : <Building2 size={21} />}
      </span>
      <span className="portal-brand-name">{brand?.name || 'PropertyHub'}</span>
    </div>
  )
}
