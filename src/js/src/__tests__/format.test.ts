import { describe, expect, it } from 'vitest'
import { costRows, replyCost } from '../utils/format'

const rows = (...pairs: [string, string][]) => pairs.map(([label, value]) => ({ label, value }))

describe('costRows', () => {
  it('splits the one total into the text and each picture', () => {
    expect(costRows(0.07, [{ model: 'venice/seedream-v5-pro', cost: 0.06 }])).toEqual(
      rows(['Text', '$0.01'], ['seedream-v5-pro', '$0.06']),
    )
  })

  it('leaves out the text when the pictures account for everything', () => {
    expect(costRows(0.06, [{ model: 'a/img', cost: 0.06 }])).toEqual(rows(['img', '$0.06']))
  })

  it('counts the earlier versions of a picture that were paid for, and Pollo credits in dollars', () => {
    expect(
      costRows(0.38, [
        { model: 'a/img', cost: 0.05, versions: [{ cost: 0.04 }, { cost: 0.03 }] },
        { model: 'pollo/vid', credits: 3 },
      ]),
    ).toEqual(rows(['Text', '$0.08'], ['img', '$0.05'], ['img, other versions', '$0.07'], ['vid', '$0.18']))
  })

  it('keeps the words showing apart from the other wordings paid for', () => {
    const media = [{ model: 'a/img', cost: 0.03 }]
    expect(costRows(0.3, media, { versions: 3, shown: 0.04 })).toEqual(
      rows(['Text', '$0.04'], ['Text, other versions', '$0.23'], ['img', '$0.03']),
    )
    expect(costRows(0.3, media, { versions: 3, shown: null })).toEqual(
      rows(['Text, all 3 versions', '$0.27'], ['img', '$0.03']),
    )
  })

  it('puts the text from before a redo with the other versions while it runs', () => {
    const media = [{ model: 'pollo/seedream55', status: 'pending', versions: [{ credits: 1.18 }] }]
    expect(costRows(0.09, media, { versions: 0, shown: 0 }).map(r => r.label)).toEqual([
      'Text, other versions',
      'seedream55, other versions',
    ])
  })

  it('treats a cent-fraction of rounding as nothing', () => {
    expect(costRows(0.06000001, [{ model: 'a/img', cost: 0.06 }])).toEqual(rows(['img', '$0.06']))
  })

  it('is just the text for a reply with no pictures', () => {
    expect(costRows(0.0021, [])).toEqual(rows(['Text', '$0.0021']))
  })
})

describe('replyCost', () => {
  it('adds what Pollo billed in credits, part credits and earlier versions included', () => {
    const media = [
      { model: 'pollo/seedream55', credits: 0.33, versions: [{ credits: 0.46 }, { credits: 9, status: 'error' }] },
    ]
    expect(replyCost(0.03, media)).toBeCloseTo(0.0774)
    expect(costRows(replyCost(0.03, media), media)).toEqual(
      rows(['Text', '$0.03'], ['seedream55', '$0.02'], ['seedream55, other versions', '$0.03']),
    )
    expect(replyCost(null, [{ model: 'a/img', cost: 0.06 }])).toBe(0) // dollars are in the reply's own cost already
  })
})
