import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import {
  ApiError,
  getAccessToken,
  health,
  login as loginRequest,
  me,
  setAccessToken,
} from './client'
import type { ApiUser } from './types'

export type BackendStatus = 'checking' | 'online' | 'offline'

interface ApiSessionValue {
  backendStatus: BackendStatus
  user: ApiUser | null
  isAuthenticated: boolean
  login: (username: string, password: string) => Promise<void>
  logout: () => void
  refreshHealth: () => Promise<void>
}

const ApiSessionContext = createContext<ApiSessionValue | null>(null)
const TOKEN_KEY = 'mapbp:api-token'
const USER_KEY = 'mapbp:api-user'

export function ApiSessionProvider({ children }: { children: ReactNode }) {
  const [backendStatus, setBackendStatus] = useState<BackendStatus>('checking')
  const [user, setUser] = useState<ApiUser | null>(() => {
    try {
      const raw = sessionStorage.getItem(USER_KEY)
      return raw ? (JSON.parse(raw) as ApiUser) : null
    } catch {
      return null
    }
  })

  const refreshHealth = useCallback(async () => {
    setBackendStatus('checking')
    try {
      await health()
      setBackendStatus('online')
    } catch {
      setBackendStatus('offline')
    }
  }, [])

  const logout = useCallback(() => {
    setAccessToken(null)
    setUser(null)
    sessionStorage.removeItem(TOKEN_KEY)
    sessionStorage.removeItem(USER_KEY)
  }, [])

  useEffect(() => {
    let cancelled = false
    const restore = async () => {
      try {
        await health()
        if (!cancelled) setBackendStatus('online')
      } catch {
        if (!cancelled) setBackendStatus('offline')
        return
      }
      const token = sessionStorage.getItem(TOKEN_KEY)
      if (!token) return
      setAccessToken(token)
      try {
        const restoredUser = await me()
        if (!cancelled) {
          setUser(restoredUser)
          sessionStorage.setItem(USER_KEY, JSON.stringify(restoredUser))
        }
      } catch {
        if (!cancelled) logout()
      }
    }
    void restore()
    return () => {
      cancelled = true
    }
  }, [logout])

  const login = useCallback(async (username: string, password: string) => {
    const response = await loginRequest(username, password)
    setAccessToken(response.access_token)
    setUser(response.user)
    setBackendStatus('online')
    sessionStorage.setItem(TOKEN_KEY, response.access_token)
    sessionStorage.setItem(USER_KEY, JSON.stringify(response.user))
  }, [])

  const value = useMemo<ApiSessionValue>(
    () => ({
      backendStatus,
      user,
      isAuthenticated: Boolean(user && getAccessToken()),
      login,
      logout,
      refreshHealth,
    }),
    [backendStatus, user, login, logout, refreshHealth],
  )

  return <ApiSessionContext.Provider value={value}>{children}</ApiSessionContext.Provider>
}

export function useApiSession() {
  const value = useContext(ApiSessionContext)
  if (!value) throw new Error('useApiSession must be used inside ApiSessionProvider')
  return value
}

export function apiErrorMessage(error: unknown) {
  if (error instanceof ApiError) return error.message
  if (error instanceof Error) return error.message
  return '未知 API 错误'
}
