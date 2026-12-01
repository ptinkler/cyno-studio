import { describe, it, expect } from 'vitest'
import { wordDiff } from '../utils/wordDiff'

describe('wordDiff', () => {
  it('marks the words added and removed, keeping the rest', () => {
    expect(wordDiff('a fox in the snow', 'a red fox in the rain')).toEqual([
      { text: 'a ', kind: 'same' },
      { text: 'red ', kind: 'added' },
      { text: 'fox in the ', kind: 'same' },
      { text: 'rain', kind: 'added' },
      { text: 'snow', kind: 'removed' },
    ])
  })

  it('an unchanged wording is all the same', () => {
    expect(wordDiff('same words', 'same words')).toEqual([{ text: 'same words', kind: 'same' }])
  })
})
