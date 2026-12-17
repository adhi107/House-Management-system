import axios, { AxiosError, AxiosInstance, InternalAxiosRequestConfig } from 'axios'
import type { PendingRoomTransfer, PortalBrand, SharedDocument } from '../types'

const BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api/v1'

// ================================================
// Axios Instance
// ================================================

export const api: AxiosInstance = axios.create({
  baseURL: BASE_URL,
  headers: { 'Content-Type': 'application/json' },
  timeout: 30000,
})

// ================================================
// Request Interceptor — Attach Bearer Token
// ================================================

api.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  const token = localStorage.getItem('access_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// ================================================
// Response Interceptor — Handle 401 / Refresh
// ================================================

export interface SessionTokens {
  access_token: string
  refresh_token: string
}

export function storeSessionTokens(tokens: SessionTokens) {
  localStorage.setItem('access_token', tokens.access_token)
  localStorage.setItem('refresh_token', tokens.refresh_token)
}

let refreshRequest: Promise<unknown> | null = null

api.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const request = error.config as (InternalAxiosRequestConfig & { _retry?: boolean }) | undefined
    if (
      error.response?.status !== 401 || !request || request._retry ||
      request.url === '/auth/login' || request.url === '/auth/register'
    ) {
      throw error
    }

    request._retry = true
    const accessToken = localStorage.getItem('access_token')
    const refreshToken = localStorage.getItem('refresh_token')
    if (accessToken && request.headers.Authorization !== `Bearer ${accessToken}`) return api(request)
    if (!refreshToken) {
      redirectToLogin()
      throw error
    }

    if (!refreshRequest) {
      refreshRequest = axios.post<SessionTokens>(`${BASE_URL}/auth/refresh`, { refresh_token: refreshToken }, { timeout: 30000 })
        .then(({ data }) => {
          if (localStorage.getItem('refresh_token') === refreshToken) storeSessionTokens(data)
        })
        .finally(() => { refreshRequest = null })
    }

    try {
      await refreshRequest
    } catch (refreshError) {
      if (
        axios.isAxiosError(refreshError) && refreshError.response?.status === 401 &&
        localStorage.getItem('refresh_token') === refreshToken
      ) {
        redirectToLogin()
      }
      throw refreshError
    }
    if (!localStorage.getItem('access_token')) throw error
    return api(request)
  },
)

function redirectToLogin() {
  clearAuth()
  if (window.location.pathname !== '/login') window.location.replace('/login')
}

export function getApiErrorMessage(error: unknown, fallback: string): string {
  if (!axios.isAxiosError<{ detail?: unknown }>(error)) return fallback

  const detail = error.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    const message = detail.find(item => typeof item?.msg === 'string')?.msg
    if (message) return message
  }
  return fallback
}

export function clearAuth() {
  localStorage.removeItem('access_token')
  localStorage.removeItem('refresh_token')
  localStorage.removeItem('user')
}

// ================================================
// API MODULES
// ================================================

// Auth
export const authApi = {
  login: (data: { email: string; password: string }) => api.post<SessionTokens>('/auth/login', data),
  register: (data: object) => api.post('/auth/register', data),
  logout: () => api.post('/auth/logout'),
  getMe: () => api.get('/auth/me'),
  getPortalBrand: (invite: string) => api.get<PortalBrand>('/auth/portal-brand', { params: { invite } }),
  getOwnerPortalBrand: (invite: string) => api.get<PortalBrand>('/auth/owner-portal-brand', { params: { invite } }),
  changePassword: (data: { current_password: string; new_password: string }) => api.post<{ data: SessionTokens }>('/auth/change-password', data),
  forgotPassword: (email: string) => api.post('/auth/forgot-password', { email }),
  resetPassword: (data: object) => api.post('/auth/reset-password', data),
}

// Super Admin
export const superAdminApi = {
  getDashboard: () => api.get('/super-admin/dashboard'),
  listOrganizations: (params?: object) => api.get('/super-admin/organizations', { params }),
  createOrganization: (data: object) => api.post('/super-admin/organizations', data),
  getOrganization: (id: string) => api.get(`/super-admin/organizations/${id}`),
  updateOrganization: (id: string, data: object) => api.put(`/super-admin/organizations/${id}`, data),
  updateOrganizationStatus: (id: string, data: { status: string; reason?: string }) =>
    api.put(`/super-admin/organizations/${id}/status`, data),
  listOwners: (params?: object) => api.get('/super-admin/owners', { params }),
  createOwner: (data: object) => api.post('/super-admin/owners', data),
  updateOwner: (id: string, data: object) => api.put(`/super-admin/owners/${id}`, data),
  getOrCreateOwnerPortalLink: (id: string) =>
    api.post<{ data: { portal_link_key: string } }>(`/super-admin/owners/${id}/portal-link`),
  resetOwnerPassword: (id: string, new_password: string) =>
    api.put(`/super-admin/owners/${id}/reset-password`, { new_password }),
  listAuditLogs: (params?: object) => api.get('/super-admin/audit-logs', { params }),
  getSettings: () => api.get('/super-admin/settings'),
  updateSettings: (data: object) => api.put('/super-admin/settings', data),
}

// Owner Dashboard
export const dashboardApi = {
  getSummary: (property_id?: string) =>
    api.get('/dashboard/summary', { params: property_id ? { property_id } : {} }),
  getTenantDashboard: () => api.get('/tenant-dashboard'),
}

// Properties
export const propertyApi = {
  list: () => api.get('/properties'),
  get: (id: string) => api.get(`/properties/${id}`),
  create: (data: object) => api.post('/properties', data),
  update: (id: string, data: object) => api.put(`/properties/${id}`, data),
  delete: (id: string) => api.delete(`/properties/${id}`),
}

// Units
export const unitApi = {
  list: (params?: object) => api.get('/units', { params }),
  get: (id: string, signal?: AbortSignal) => api.get(`/units/${id}`, { signal }),
  create: (data: object) => api.post('/units', data),
  update: (id: string, data: object) => api.put(`/units/${id}`, data),
  setMoveOutNotice: (id: string, data: {
    planned_vacate_date: string | null
    tenant_id?: string
    tenant_assignment_id?: string
  }) => api.put(`/units/${id}/move-out-notice`, data),
  delete: (id: string) => api.delete(`/units/${id}`),
}

// Tenants
export const tenantApi = {
  list: (params?: object) => api.get('/tenants', { params }),
  get: (id: string) => api.get(`/tenants/${id}`),
  create: (data: object) => api.post<{ data: { id: string; portal_login_id: string | null; portal_link_key: string | null; unit_id?: string | null; booking_deferred?: boolean } }>('/tenants', data),
  update: (id: string, data: object) => api.put(`/tenants/${id}`, data),
  setPortalPassword: (id: string, temporary_password: string) =>
    api.put<{ data: { portal_login_id: string; portal_link_key: string } }>(`/tenants/${id}/portal-access`, { temporary_password }),
  getOrCreatePortalLink: (id: string) => api.post<{ data: { portal_link_key: string } }>(`/tenants/${id}/portal-link`),
  assign: (data: object) => api.post('/tenants/assign', data),
  assignBookedRoom: (id: string, bookingId: string) => api.post(`/tenants/${id}/assign-booking/${bookingId}`),
  vacate: (id: string) => api.post(`/tenants/${id}/vacate`),
  transferRoom: (id: string, data: object) => api.post<{ data: PendingRoomTransfer }>(`/tenants/${id}/room-transfer`, data),
  cancelRoomTransfer: (id: string, transferId: string) => api.delete(`/tenants/${id}/room-transfer/${transferId}`),
}

// Rent & Payments
export function paymentRequestKey(previous: { payload: string; key: string } | null, data: object) {
  const payload = JSON.stringify(data)
  return previous?.payload === payload ? previous : { payload, key: crypto.randomUUID() }
}

export const rentApi = {
  listInvoices: (params?: object) => api.get('/rent/invoices', { params }),
  getInvoice: (id: string) => api.get(`/rent/invoices/${id}`),
  createInvoice: (data: object) => api.post('/rent/invoices', data),
  generateMonthly: (data: object) => api.post('/rent/generate', data),
  recordPayment: (data: object, key: string) => api.post('/rent/payments', data, { headers: { 'Idempotency-Key': key } }),
  listPayments: (params?: object) => api.get('/rent/payments', { params }),
  reportPayment: (invoiceId: string, data: object) => api.post(`/rent/invoices/${invoiceId}/report-payment`, data),
  verifyPayment: (invoiceId: string, data: object) => api.post(`/rent/invoices/${invoiceId}/verify-payment`, data),
  updateInvoice: (invoiceId: string, data: object) => api.patch(`/rent/invoices/${invoiceId}`, data),
  deleteInvoice: (invoiceId: string) => api.delete(`/rent/invoices/${invoiceId}`),
  sendReminders: (data: object) => api.post('/rent/remind', data),
}

// Maintenance
export const maintenanceApi = {
  list: (params?: object) => api.get('/maintenance', { params }),
  create: (data: object) => api.post('/maintenance', data),
  get: (id: string) => api.get(`/maintenance/${id}`),
  update: (id: string, data: object) => api.put(`/maintenance/${id}`, data),
}

// Expenses
export const expenseApi = {
  list: (params?: object) => api.get('/expenses', { params }),
  create: (data: object) => api.post('/expenses', data),
  delete: (id: string) => api.delete(`/expenses/${id}`),
}

// Agreements
export const agreementApi = {
  list: (params?: object) => api.get('/agreements', { params }),
  create: (data: object) => api.post('/agreements', data),
}

// Documents
const uploadDocument = (formData: FormData) =>
  api.post<{ data: { id: string; filename: string; url: string } }>(
    '/documents/upload', formData, { headers: { 'Content-Type': 'multipart/form-data' } },
  )

export const documentApi = {
  list: (params?: object) => api.get<{ data: SharedDocument[] }>('/documents', { params }),
  upload: uploadDocument,
  uploadPaymentProof: async (invoiceId: string, invoiceNumber: string | undefined, file: File) => {
    const formData = new FormData()
    formData.append('file', file)
    formData.append('entity_type', 'payment')
    formData.append('entity_id', invoiceId)
    formData.append('name', invoiceNumber ? `Payment proof for ${invoiceNumber}` : 'Payment proof')
    const { data } = await uploadDocument(formData)
    return data.data.url
  },
  preview: (id: string, signal: AbortSignal) =>
    api.get<Blob>(`/documents/${id}/preview`, { responseType: 'blob', signal }),
  download: (id: string) => api.get<Blob>(`/documents/${id}/download`, { responseType: 'blob' }),
  delete: (id: string) => api.delete(`/documents/${id}`),
}

// Notifications
export const notificationApi = {
  list: () => api.get('/notifications'),
  markRead: (id: string) => api.put(`/notifications/${id}/read`),
  markAllRead: () => api.put('/notifications/mark-all-read'),
  delete: (id: string) => api.delete(`/notifications/${id}`),
  clearAll: () => api.delete('/notifications'),
}

// Announcements
export const announcementApi = {
  list: () => api.get('/announcements'),
  create: (data: object) => api.post('/announcements', data),
}

// SMTP & Email Gateway
export const smtpApi = {
  getAdminConfig: () => api.get('/smtp/admin'),
  updateAdminConfig: (data: object) => api.put('/smtp/admin', data),
  testAdminSmtp: (data: object) => api.post('/smtp/admin/test', data),
  getOwnerConfig: () => api.get('/smtp/owner'),
  updateOwnerConfig: (data: object) => api.put('/smtp/owner', data),
  testOwnerSmtp: (data: object) => api.post('/smtp/owner/test', data),
  sendOwnerEmail: (data: object) => api.post('/smtp/owner/send', data),
  getOwnerLogs: () => api.get('/smtp/owner/logs'),
}


// Central WhatsApp configuration stays server-side; keys are never persisted by this client.
const integrationPath = (orgId: string) => `/super-admin/organizations/${orgId}/whatsapp`
export const whatsappApi = {
  configuration: (orgId: string) => api.get(integrationPath(orgId)),
  saveSettings: (
    orgId: string,
    payload: {
      enabled_events?: Record<string, boolean>
      rent_notifications?: Record<string, unknown>
    }
  ) => api.put(integrationPath(orgId), payload),
  sync: (orgId: string) => api.post(`${integrationPath(orgId)}/sync`),
  discover: (orgId: string) => api.get(`${integrationPath(orgId)}/platform/events`),
  recipients: (orgId: string, role: string, search: string, page: number) => api.get(`${integrationPath(orgId)}/recipients`, { params: { role, search, page } }),
  consent: (orgId: string, role: string, id: string, data: object) => api.put(`${integrationPath(orgId)}/recipients/${role}/${id}`, data),
  deliveries: (params: object, orgId?: string) => api.get(orgId ? `${integrationPath(orgId)}/deliveries` : '/whatsapp/deliveries', { params }),
  businessSettings: (orgId: string) => api.get(`${integrationPath(orgId)}/business-settings`),
  saveBusinessSettings: (orgId: string, data: object) => api.put(`${integrationPath(orgId)}/business-settings`, data),
  rotateLookupKey: (orgId: string) => api.post(`${integrationPath(orgId)}/lookup-key`, { days: 30 }),
  revokeLookupKey: (orgId: string) => api.delete(`${integrationPath(orgId)}/lookup-key`),
}
