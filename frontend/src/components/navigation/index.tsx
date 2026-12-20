import React, { useState } from 'react'
import { Link, NavLink, useNavigate, useLocation } from 'react-router-dom'
import {
  Home, Building2, Users, CreditCard, Wrench, MoreHorizontal,
  FileText, BarChart2, Bell, Settings, LogOut, ChevronLeft, ChevronRight,
  DollarSign, Zap, FileCheck, Megaphone, TrendingUp, PanelLeft,
  ShieldCheck, Search, Sparkles, Building, ScrollText, ArrowLeft, Mail, MessageSquare
} from 'lucide-react'
import { useAuth } from '../../contexts/AuthContext'
import { Avatar } from '../ui'
import { ThemeToggle } from '../ui/ThemeToggle'
import { notificationApi } from '../../api/client'
import { PortalBrandMark } from '../branding/PortalBrandMark'

// ================================================
// MULTI-PERSONA DESKTOP SIDEBAR
// ================================================

interface NavGroup {
  title?: string
  items: { to: string; icon: any; label: string }[]
}

const OWNER_SECTIONS: NavGroup[] = [
  {
    title: 'CORE MANAGEMENT',
    items: [
      { to: '/owner/dashboard', icon: Home, label: 'Dashboard' },
      { to: '/owner/properties', icon: Building2, label: 'Properties' },
      { to: '/owner/units', icon: PanelLeft, label: 'Units' },
      { to: '/owner/tenants', icon: Users, label: 'Tenants & Residents' },
    ],
  },
  {
    title: 'FINANCE & LEASING',
    items: [
      { to: '/owner/rent', icon: CreditCard, label: 'Rent Manager' },
      { to: '/owner/payments', icon: DollarSign, label: 'Payment Records' },
      { to: '/owner/agreements', icon: FileCheck, label: 'Rental Agreements' },
      { to: '/owner/expenses', icon: TrendingUp, label: 'Expenses' },
    ],
  },
  {
    title: 'OPERATIONS',
    items: [
      { to: '/owner/maintenance', icon: Wrench, label: 'Maintenance' },
      { to: '/owner/documents', icon: FileText, label: 'Documents' },
      { to: '/owner/announcements', icon: Megaphone, label: 'Announcements' },
      { to: '/owner/smtp', icon: Mail, label: 'Email & SMTP' },
      { to: '/owner/whatsapp', icon: Bell, label: 'WhatsApp deliveries' },
      { to: '/owner/reports', icon: BarChart2, label: 'Reports & Analytics' },
    ],
  },
]

const TENANT_SECTIONS: NavGroup[] = [
  {
    title: 'OVERVIEW',
    items: [
      { to: '/tenant/dashboard', icon: Home, label: 'Dashboard' },
    ],
  },
  {
    title: 'BILLS & RECEIPTS',
    items: [
      { to: '/tenant/rent', icon: CreditCard, label: 'Rent Invoices' },
      { to: '/tenant/payments', icon: DollarSign, label: 'Payment Receipts' },
    ],
  },
  {
    title: 'SERVICES & LEASE',
    items: [
      { to: '/tenant/maintenance', icon: Wrench, label: 'Maintenance' },
      { to: '/tenant/agreements', icon: FileCheck, label: 'Lease Agreement' },
      { to: '/tenant/documents', icon: FileText, label: 'My Documents' },
      { to: '/tenant/notifications', icon: Bell, label: 'Announcements' },
    ],
  },
]

const SUPERADMIN_SECTIONS: NavGroup[] = [
  {
    title: 'OVERVIEW',
    items: [
      { to: '/super-admin/dashboard', icon: Home, label: 'Platform Overview' },
    ],
  },
  {
    title: 'ORGANIZATIONS & OWNERS',
    items: [
      { to: '/super-admin/organizations', icon: Building, label: 'Organizations' },
      { to: '/super-admin/owners', icon: Users, label: 'Property Owners' },
    ],
  },
  {
    title: 'GOVERNANCE',
    items: [
      { to: '/super-admin/whatsapp', icon: MessageSquare, label: 'WhatsApp Config' },
      { to: '/super-admin/smtp', icon: Mail, label: 'Mail SMTP Gateway' },
      { to: '/super-admin/audit-logs', icon: ScrollText, label: 'Audit Logs' },
      { to: '/super-admin/settings', icon: Settings, label: 'Platform Settings' },
    ],
  },
]

export function DesktopSidebar({ role = 'owner' }: { role?: 'owner' | 'tenant' | 'super_admin' }) {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const [collapsed, setCollapsed] = useState(false)

  const handleLogout = async () => {
    await logout()
    navigate('/login')
  }

  const sections =
    role === 'super_admin'
      ? SUPERADMIN_SECTIONS
      : role === 'tenant'
      ? TENANT_SECTIONS
      : OWNER_SECTIONS

  const portalConfig = {
    super_admin: {
      name: 'Super Admin',
      badge: 'Platform administration',
      icon: ShieldCheck,
      notifLink: '/super-admin/notifications',
      settingsLink: '/super-admin/settings',
    },
    tenant: {
      name: 'PropertyHub',
      badge: 'Resident portal',
      icon: Home,
      notifLink: '/tenant/notifications',
      settingsLink: '/tenant/settings',
    },
    owner: {
      name: 'PropertyHub',
      badge: 'Owner portal',
      icon: Building2,
      notifLink: '/owner/notifications',
      settingsLink: '/owner/settings',
    },
  }[role]
  const BrandIcon = portalConfig.icon

  return (
    <aside className="sidebar hidden-mobile" data-collapsed={collapsed}>
      <div className="sidebar-brand">
        <span className="sidebar-brand-mark">
          <BrandIcon size={22} aria-hidden="true" />
        </span>
        {!collapsed && (
          <div className="sidebar-brand-text">
            <span className="sidebar-brand-name">{portalConfig.name}</span>
            <span className="sidebar-brand-role">{portalConfig.badge}</span>
          </div>
        )}
      </div>
      <nav className="sidebar-nav-container" aria-label="Main navigation">
        {sections.map(section => (
          <div key={section.title} className="sidebar-section">
            {!collapsed && section.title && <span className="sidebar-section-title">{section.title}</span>}
            {section.items.map(({ to, icon: Icon, label }) => (
              <NavLink
                key={to}
                to={to}
                className={({ isActive }) => `sidebar-nav-item${isActive ? ' active' : ''}`}
                aria-label={collapsed ? label : undefined}
                title={collapsed ? label : undefined}
              >
                <Icon size={18} aria-hidden="true" />
                {!collapsed && <span>{label}</span>}
              </NavLink>
            ))}
          </div>
        ))}
      </nav>
      <div className="sidebar-footer">
        <NavLink
          to={portalConfig.notifLink}
          className={({ isActive }) => `sidebar-nav-item${isActive ? ' active' : ''}`}
          aria-label={collapsed ? 'Notifications' : undefined}
          title={collapsed ? 'Notifications' : undefined}
        >
          <Bell size={18} aria-hidden="true" />
          {!collapsed && <span>Notifications</span>}
        </NavLink>
        <NavLink
          to={portalConfig.settingsLink}
          className={({ isActive }) => `sidebar-nav-item${isActive ? ' active' : ''}`}
          aria-label={collapsed ? 'Settings' : undefined}
          title={collapsed ? 'Settings' : undefined}
        >
          <Settings size={18} aria-hidden="true" />
          {!collapsed && <span>Settings</span>}
        </NavLink>

        {!collapsed && user && (
          <div className="sidebar-account">
            <Avatar name={user.full_name} src={user.profile_photo} size="sm" />
            <div className="sidebar-account-text">
              <p>{user.full_name}</p>
              <span>{user.organization_name || portalConfig.badge}</span>
            </div>
            <button className="sidebar-sign-out" type="button" onClick={handleLogout} title="Sign out" aria-label="Sign out">
              <LogOut size={16} aria-hidden="true" />
            </button>
          </div>
        )}
        <button
          type="button"
          onClick={() => setCollapsed(!collapsed)}
          className="sidebar-nav-item sidebar-collapse"
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          aria-expanded={!collapsed}
        >
          {collapsed ? <ChevronRight size={16} aria-hidden="true" /> : <ChevronLeft size={16} aria-hidden="true" />}
          {!collapsed && <span>Collapse sidebar</span>}
        </button>
      </div>
    </aside>
  )
}

export function AppTopBar() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const [unreadCount, setUnreadCount] = useState(0)
  const portal = user?.role === 'super_admin' ? 'super-admin' : user?.role === 'tenant' ? 'tenant' : 'owner'
  const isDashboard = pathname.replace(/\/$/, '') === `/${portal}/dashboard`
  const accountRoute = `/${portal}/${portal === 'super-admin' ? 'more' : 'profile'}`
  const brand = portal === 'tenant' ? user?.portal_brand : undefined
  const accountName = user?.full_name?.trim() || 'Account'
  const portalName = portal === 'super-admin' ? 'Platform administration' : portal === 'tenant' ? 'Resident portal' : 'Owner portal'

  React.useEffect(() => {
    let active = true

    async function loadUnread() {
      try {
        const { data } = await notificationApi.list()
        if (active) setUnreadCount(data.unread_count ?? 0)
      } catch {
        // Keep the last known count if the notification request fails.
      }
    }

    void loadUnread()
    const interval = window.setInterval(loadUnread, 20000)
    return () => {
      active = false
      window.clearInterval(interval)
    }
  }, [pathname, user?.id])

  return (
    <header className={`app-top-bar${isDashboard ? ' app-top-bar-dashboard' : ''}${brand ? ' app-top-bar-branded' : ''}`}>
      {brand && <PortalBrandMark brand={brand} />}
      <div className="app-top-bar-desktop hidden-mobile">
        {!isDashboard && (
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => navigate(-1)}>
            <ArrowLeft size={15} aria-hidden="true" /> Back
          </button>
        )}
        <label className="app-top-bar-search">
          <Search size={17} aria-hidden="true" />
          <input
            type="search"
            aria-label="Search PropertyHub"
            placeholder="Search flats, tenants, invoices…"
            className="input"
          />
        </label>
      </div>

      <div className="app-top-bar-actions">
        <Link to={accountRoute} className="app-account" aria-label={`Account for ${accountName}`}>
          <span className="app-account-avatar" aria-hidden="true">
            <Avatar name={accountName} src={user?.profile_photo} size="sm" />
          </span>
          <span className="app-account-text">
            <span className="app-account-name">{accountName}</span>
            <span className="app-account-context mobile-only">{user?.organization_name || portalName}</span>
          </span>
        </Link>
        <div className="app-top-bar-action-group">
          <ThemeToggle />
          <Link
            to={`/${portal}/notifications`}
            className="app-notifications"
            aria-label={unreadCount > 0 ? `Notifications, ${unreadCount} unread` : 'Notifications'}
            title="Notifications"
          >
            <Bell size={20} aria-hidden="true" />
            {unreadCount > 0 && (
              <span className="app-notifications-count" aria-hidden="true">
                {unreadCount > 9 ? '9+' : unreadCount}
              </span>
            )}
          </Link>
        </div>
      </div>
    </header>
  )
}

interface MobileHeaderProps {
  title: string
  showBack?: boolean
  onBack?: () => void
  rightAction?: React.ReactNode
}

export function MobileHeader({ title, showBack = true, onBack, rightAction }: MobileHeaderProps) {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const dashboardPath = pathname.split('/').slice(0, 2).join('/') + '/dashboard'

  const goBack = () => {
    if (window.history.state?.idx > 0) {
      navigate(-1)
    } else {
      navigate(dashboardPath, { replace: true })
    }
  }

  return (
    <header className="mobile-app-header mobile-only">
      {showBack && (
        <button type="button" className="header-icon-btn" onClick={onBack ?? goBack} aria-label="Go back">
          <ChevronLeft size={22} aria-hidden="true" />
        </button>
      )}
      <h1 className="mobile-header-title">{title}</h1>
      <div className="mobile-header-actions">
        <ThemeToggle />
        {rightAction}
      </div>
    </header>
  )
}

// ================================================
// MOBILE BOTTOM NAVIGATION (PLAY STORE / M3 STYLE)
// ================================================

const SUPERADMIN_BOTTOM_NAV = [
  { to: '/super-admin/dashboard', icon: Home, label: 'Home' },
  { to: '/super-admin/organizations', icon: Building, label: 'Organizations' },
  { to: '/super-admin/owners', icon: Users, label: 'Owners' },
  { to: '/super-admin/more', icon: MoreHorizontal, label: 'More' },
]

const OWNER_BOTTOM_NAV = [
  { to: '/owner/dashboard', icon: Home, label: 'Home' },
  { to: '/owner/properties', icon: Building2, label: 'Buildings' },
  { to: '/owner/rent', icon: CreditCard, label: 'Rent' },
  { to: '/owner/maintenance', icon: Wrench, label: 'Fixes' },
  { to: '/owner/more', icon: MoreHorizontal, label: 'More' },
]

const TENANT_BOTTOM_NAV = [
  { to: '/tenant/dashboard', icon: Home, label: 'Home' },
  { to: '/tenant/rent', icon: CreditCard, label: 'Rent' },
  { to: '/tenant/maintenance', icon: Wrench, label: 'Service' },
  { to: '/tenant/documents', icon: FileText, label: 'Docs' },
  { to: '/tenant/more', icon: MoreHorizontal, label: 'More' },
]

interface MobileBottomNavProps {
  role?: 'owner' | 'tenant' | 'super_admin'
}

export function MobileBottomNav({ role = 'owner' }: MobileBottomNavProps) {
  const items =
    role === 'super_admin'
      ? SUPERADMIN_BOTTOM_NAV
      : role === 'tenant'
      ? TENANT_BOTTOM_NAV
      : OWNER_BOTTOM_NAV

  return (
    <nav className="mobile-bottom-nav" aria-label="Main navigation">
      {items.map(({ to, icon: Icon, label }) => (
        <NavLink
          key={to}
          to={to}
          className={({ isActive }) => `bottom-nav-item ${isActive ? 'active' : ''}`}
          aria-label={label}
        >
          <div className="nav-icon-wrapper">
            <Icon size={20} className="bottom-nav-icon" />
          </div>
          <span className="bottom-nav-label">{label}</span>
        </NavLink>
      ))}
    </nav>
  )
}
