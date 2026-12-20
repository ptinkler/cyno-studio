import type { components } from '../api/schema'
import { api } from './useApi'

// The storage check (admin only; see web/storage): files on disk no user's Media list can show
export type DeadFile = components['schemas']['DeadFile']
export type DeadGroup = DeadFile['group']

const enc = encodeURIComponent

export const scanStorage = () => api.get('/api/admin/storage')
export const deleteDeadFiles = (paths: readonly string[]) =>
  api.post('/api/admin/storage/delete', { paths: [...paths] })
export const deadFileUrl = (path: string) => `/api/admin/storage/file?path=${enc(path)}`
export const deadThumbUrl = (path: string) => `/api/admin/storage/thumb?path=${enc(path)}`
// A group's dead files as a zip, or only those under one folder
export const deadZipUrl = (group: DeadGroup, folder = '') =>
  `/api/admin/storage/download?group=${group}${folder ? `&folder=${enc(folder)}` : ''}`

// Disk use and limits (web/storage/quota_routes): your own, and (admin) everyone's with the limits to set
export type UserStorage = components['schemas']['UserStorage']
export const myStorage = () => api.get('/api/storage')
export const usersStorage = () => api.get('/api/admin/storage/users')
export const setDiskQuota = (userId: string, quotaMb: number | null) =>
  api.put(`/api/admin/storage/users/${enc(userId)}/quota`, { quota_mb: quotaMb })
