import { describe, expect, it } from 'vitest'
import { groupDeadFiles } from '../utils/deadFiles'
import { bytes } from '../utils/bytes'
import type { DeadFile } from '../composables/storageApi'

const file = (path: string, group: DeadFile['group'], size = 10): DeadFile => ({
  path,
  group,
  size,
  modified: '2026-12-01T00:00:00+00:00',
  kind: 'image',
})

describe('groupDeadFiles', () => {
  it('groups in a fixed order, split by folder, with counts and sizes, leaving out empty groups', () => {
    const groups = groupDeadFiles([
      file('library/up.png', 'library'),
      file('chat/a/x.png', 'ownerless', 5),
      file('chat/a/y.png', 'ownerless', 7),
      file('chat/b/z.png', 'ownerless'),
    ])
    expect(groups.map(g => g.key)).toEqual(['ownerless', 'library'])
    const [ownerless] = groups
    expect(ownerless?.count).toBe(3)
    expect(ownerless?.size).toBe(22)
    expect(ownerless?.folders.map(f => [f.path, f.files.length, f.size])).toEqual([
      ['chat/a', 2, 12],
      ['chat/b', 1, 10],
    ])
  })
})

describe('bytes', () => {
  it('reads as a person would say it', () => {
    expect(bytes(512)).toBe('512 B')
    expect(bytes(1536)).toBe('1.5 KB')
    expect(bytes(25 * 1024 ** 2)).toBe('25 MB')
    expect(bytes(3 * 1024 ** 3)).toBe('3.0 GB')
  })
})
