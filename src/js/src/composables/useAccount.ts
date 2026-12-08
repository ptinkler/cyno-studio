import { api } from './useApi'

// Account + per-user keys (OAuth sign-in, admin, provider keys).
export const fetchAuthProviders = () => api.get('/api/auth/providers')
// Ends every other device's login; this one stays signed in.
export const signOutOtherDevices = () => api.post('/api/auth/logout-others')
export const fetchUserKeys = () => api.get('/api/keys')
export const saveUserKeys = (keys: Record<string, string | null>) => api.put('/api/keys', { keys })

// Per-user upload address: where source files go for Pollo to fetch ("" = Pollo's own upload).
export const fetchUploadSettings = () => api.get('/api/settings/uploads')
export const saveUploadSetting = (target: string) => api.put('/api/settings/uploads', { target })
export const testUploadSetting = (target: string | null) => api.post('/api/settings/uploads/test', { target })

// Provider sign-in is a full-page redirect so the OAuth cookies land correctly.
export const authLoginUrl = (provider: string) => `/api/auth/login/${provider}`

export const PROVIDER_LABELS: Record<string, string> = { google: 'Google', microsoft: 'Microsoft', x: 'X' }
export const KEY_PROVIDERS = [
  { id: 'pollo', label: 'Pollo' },
  { id: 'venice', label: 'Venice' },
  { id: 'openrouter', label: 'OpenRouter' },
] as const
