import React, { createContext, useContext, useState, useEffect, useCallback } from 'react'
import { User } from '../types'
import { authApi, clearAuth, storeSessionTokens } from '../api/client'

interface AuthContextType {
  user: User | null
  isAuthenticated: boolean
  isSuperAdmin: boolean
  isOwner: boolean
  isTenant: boolean
  isLoading: boolean
  login: (email: string, password: string) => Promise<User>
  logout: () => Promise<void>
  changePassword: (currentPassword: string, newPassword: string) => Promise<void>
  updateUser: (user: Partial<User>) => void
}

const AuthContext = createContext<AuthContextType | null>(null)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [isLoading, setIsLoading] = useState(true)

  const isAuthenticated = !!user
  const isSuperAdmin = user?.role === 'super_admin'
  const isOwner = user?.role === 'owner'
  const isTenant = user?.role === 'tenant'

  useEffect(() => {
    let active = true

    async function restoreSession() {
      try {
        if (!localStorage.getItem('access_token')) return
        const { data } = await authApi.getMe()
        if (active) {
          setUser(data)
          localStorage.setItem('user', JSON.stringify(data))
        }
      } catch {
        if (active) clearAuth()
      } finally {
        if (active) setIsLoading(false)
      }
    }

    void restoreSession()
    return () => { active = false }
  }, [])

  const login = useCallback(async (email: string, password: string): Promise<User> => {
    const { data: tokens } = await authApi.login({ email, password })
    storeSessionTokens(tokens)
    try {
      const { data: userData } = await authApi.getMe()
      setUser(userData)
      localStorage.setItem('user', JSON.stringify(userData))
      return userData
    } catch (error) {
      clearAuth()
      throw error
    }
  }, [])

  const logout = useCallback(async () => {
    try {
      await authApi.logout()
    } catch {
      // Clear the local session even if the server is unreachable.
    } finally {
      clearAuth()
      setUser(null)
    }
  }, [])

  const updateUser = useCallback((updates: Partial<User>) => {
    setUser((prev) => {
      if (!prev) return prev
      const updated = { ...prev, ...updates }
      localStorage.setItem('user', JSON.stringify(updated))
      return updated
    })
  }, [])

  const changePassword = useCallback(async (currentPassword: string, newPassword: string) => {
    const { data } = await authApi.changePassword({ current_password: currentPassword, new_password: newPassword })
    storeSessionTokens(data.data)
    updateUser({ must_change_password: false })
  }, [updateUser])

  return (
    <AuthContext.Provider value={{ user, isAuthenticated, isSuperAdmin, isOwner, isTenant, isLoading, login, logout, changePassword, updateUser }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used within AuthProvider')
  return ctx
}
