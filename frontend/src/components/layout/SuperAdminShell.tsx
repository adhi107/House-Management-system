import { Navigate, Outlet } from 'react-router-dom'
import { useAuth } from '../../contexts/AuthContext'
import { AppTopBar, DesktopSidebar, MobileBottomNav } from '../navigation'
import { PageLoader } from './AppShell'

export function SuperAdminShell() {
  const { isSuperAdmin, isLoading } = useAuth()
  if (isLoading) return <PageLoader />
  if (!isSuperAdmin) return <Navigate to="/login" replace />

  return (
    <div className="app-shell-root">
      {/* Desktop Sidebar */}
      <DesktopSidebar role="super_admin" />

      {/* Main App Container */}
      <div className="app-main-viewport">
        <AppTopBar />
        <main className="app-content-area">
          <Outlet />
        </main>
      </div>

      {/* Mobile Bottom Navigation (Visible on mobile only) */}
      <div className="mobile-only">
        <MobileBottomNav role="super_admin" />
      </div>
    </div>
  )
}
