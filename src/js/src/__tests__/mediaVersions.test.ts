import { describe, it, expect } from 'vitest'
import type { MediaCard } from '../composables/chatConversationsApi'
import { afterHiding, earlierWording, hiddenCount, stepFrom, steps, versionEntries } from '../utils/mediaVersions'
import { mediaCard } from './models'

// v0 (a picture), v1 (failed, hidden), v2 (live, showing)
const card = (over: Partial<MediaCard> = {}): MediaCard =>
  mediaCard({
    id: 'm1',
    file: 'c.png',
    versions: [
      { file: 'a.png', status: 'done' },
      { status: 'error', error: 'nope', hidden: true },
    ],
    version_shown: 2,
    ...over,
  })

describe('mediaVersions', () => {
  it('counts the versions as the server does, failed ones included', () => {
    expect(versionEntries(card()).map(v => [v.index, v.failed, v.hidden])).toEqual([
      [0, false, false],
      [1, true, true],
      [2, false, false],
    ])
    expect(hiddenCount(card())).toBe(1)
  })

  it('the arrows skip hidden versions unless asked to show them', () => {
    expect(steps(card(), false)).toEqual([0, 2])
    expect(stepFrom(card(), -1, false)).toBe(0)
    expect(stepFrom(card(), -1, true)).toBe(1)
    expect(stepFrom(card(), 1, false)).toBeNull()
  })

  it('a failed live attempt is a version too', () => {
    const failed = card({ file: null, status: 'error', error: 'x', version_shown: null })
    expect(versionEntries(failed)).toHaveLength(3)
    expect(afterHiding(failed)).toBe(0) // the hidden failed one is skipped
  })

  it('says when something came from an earlier wording', () => {
    expect(earlierWording(0, 1, ['a fox', 'a red fox'])).toBe('a fox')
    expect(earlierWording(1, 1, ['a fox', 'a red fox'])).toBeNull()
    expect(earlierWording(null, 1, [])).toBeNull()
  })
})
