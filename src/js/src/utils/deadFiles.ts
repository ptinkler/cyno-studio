import type { DeadFile, DeadGroup } from '../composables/storageApi'

// The storage check's files as groups (in a fixed order), each split by the folder its files are in

export interface DeadFolder {
  path: string
  files: DeadFile[]
  size: number
}

export interface DeadFileGroup {
  key: DeadGroup
  label: string
  hint: string
  folders: DeadFolder[]
  count: number
  size: number
}

const GROUPS: readonly { key: DeadGroup; label: string; hint: string }[] = [
  { key: 'ownerless', label: 'Chat folders with no owner', hint: 'No chat of anyone has this folder.' },
  { key: 'deleting', label: 'Unfinished chat deletes', hint: 'A chat delete stopped halfway.' },
  { key: 'library', label: 'Library files with no user', hint: 'Outside any user’s library, or of a user gone.' },
  { key: 'stray', label: 'Other files', hint: 'Not a picture, video or sound, or somewhere the app never looks.' },
]

const folderOf = (path: string): string => path.slice(0, path.lastIndexOf('/'))
const sum = (files: readonly DeadFile[]): number => files.reduce((n, f) => n + f.size, 0)

export function groupDeadFiles(files: readonly DeadFile[]): DeadFileGroup[] {
  return GROUPS.flatMap(g => {
    const mine = files.filter(f => f.group === g.key)
    if (!mine.length) return []
    const byFolder = new Map<string, DeadFile[]>()
    for (const f of mine) byFolder.set(folderOf(f.path), [...(byFolder.get(folderOf(f.path)) ?? []), f])
    const folders = [...byFolder].map(([path, inside]) => ({ path, files: inside, size: sum(inside) }))
    return [{ ...g, folders, count: mine.length, size: sum(mine) }]
  })
}
