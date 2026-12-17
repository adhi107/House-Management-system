import { MobilePage } from '../../components/layout/AppShell'
import { MobileHeader } from '../../components/navigation'
import DeliveryHistory from '../../components/whatsapp/DeliveryHistory'

export default function WhatsAppDeliveriesPage() {
  return <MobilePage role="owner" header={<MobileHeader title="WhatsApp deliveries" showBack />}>
    <DeliveryHistory />
  </MobilePage>
}
