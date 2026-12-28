// Display formatting shared by the chat views

/** "openai/gpt-image-1" → "gpt-image-1" (Pollo's "pollo/<key>" likewise). */
export const shortModel = (id: string | null | undefined): string => (id ?? '').split('/').pop() ?? ''

/** OpenRouter dollar cost; sub-cent amounts keep 4 decimals. '' for none. */
export const fmtCost = (cost: number | null | undefined): string => {
  if (!cost) return ''
  return cost < 0.01 ? `$${cost.toFixed(4)}` : `$${cost.toFixed(2)}`
}

/** Pollo bills in credits; its API converts them to USD at this fixed rate. */
const POLLO_USD_PER_CREDIT = 0.06
export const creditsToUsd = (credits: number | null | undefined): number => (credits ?? 0) * POLLO_USD_PER_CREDIT

const HUE_STEPS = 360

// A steady colour for an instruction snippet, from its name: the dot that
// tells snippets apart when their chips are cut short
export function instructionColor(name: string | null | undefined): string {
  let hue = 0
  for (const ch of name ?? '') hue = (hue * 31 + (ch.codePointAt(0) ?? 0)) % HUE_STEPS
  return `hsl(${String(hue)} 70% 62%)`
}

const SECONDS_PER_MINUTE = 60

// Seconds as m:ss ("0:05", "1:12")
export const fmtDuration = (seconds: number): string =>
  `${String(Math.floor(seconds / SECONDS_PER_MINUTE))}:${String(Math.round(seconds % SECONDS_PER_MINUTE)).padStart(2, '0')}`

/** Less than this left over (in dollars) is rounding, not a cost. */
const COST_EPSILON = 0.00005

interface Charge {
  cost?: number | null | undefined
  credits?: number | null | undefined
  status?: string | null | undefined
}

interface PricedPicture extends Charge {
  model?: string | null | undefined
  versions?: readonly Charge[] | null | undefined
}

export interface CostRow {
  label: string
  value: string
}

const costRow = (label: string, cost: number): CostRow[] => (cost ? [{ label, value: fmtCost(cost) }] : [])

/** What one generation cost in dollars: Pollo's credits converted, or the provider's own figure. */
const charge = ({ cost, credits }: Charge): number => (credits ? creditsToUsd(credits) : (cost ?? 0))

const sum = (amounts: readonly number[]): number => amounts.reduce((total, n) => total + n, 0)

/** A picture and its other versions, those that were paid for (a failed one isn't billed). */
const charges = (item: PricedPicture): Charge[] => [item, ...(item.versions ?? [])].filter(c => c.status !== 'error')

/** A reply's whole cost in dollars: `cost` (the text, and media billed in dollars) plus what Pollo billed in credits. */
export const replyCost = (cost: number | null | undefined, media: readonly PricedPicture[]): number =>
  (cost ?? 0) + creditsToUsd(sum(media.flatMap(charges).map(c => c.credits ?? 0)))

function pictureRows(item: PricedPicture): CostRow[] {
  const name = shortModel(item.model) || 'Picture'
  return [
    ...costRow(name, sum(charges({ ...item, versions: [] }).map(charge))),
    ...costRow(`${name}, other versions`, sum(charges({ ...item, status: 'error' }).map(charge))),
  ]
}

export interface Words {
  /** How many wordings the reply has had (0 or 1: written once). */
  versions?: number | undefined
  /** Dollars the wording showing cost (null: not noted, for one written again before costs were kept apart). */
  shown?: number | null | undefined
}

function textRows(text: number, { versions = 0, shown }: Words): CostRow[] {
  if (versions < 2) return costRow('Text', text)
  if (shown == null) return costRow(`Text, all ${String(versions)} versions`, text)
  const earlier = text - shown
  return [...costRow('Text', shown), ...(earlier > COST_EPSILON ? costRow('Text, other versions', earlier) : [])]
}

/**
 * What a reply's one total is made of: the text, then every picture or clip (and the earlier versions of it
 * that were paid for). Whatever the pictures don't account for is the text; `words` says how much of it the
 * wording showing cost, so the ones before it get their own row.
 */
export function costRows(total: number, media: readonly PricedPicture[], words: Words = {}): CostRow[] {
  const text = total - sum(media.flatMap(charges).map(charge))
  return [...(text > COST_EPSILON ? textRows(text, words) : []), ...media.flatMap(pictureRows)]
}
