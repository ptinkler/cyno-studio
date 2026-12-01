// What changed between two wordings, word by word (spaces kept), for showing a prompt's history.

export interface DiffPart {
  text: string
  kind: 'same' | 'added' | 'removed'
}

const MAX_TOKENS = 2000 // beyond this the table gets big: the newer one is shown whole as added

const tokens = (text: string): string[] => text.split(/(\s+)/).filter(Boolean)

/** The longest-common-subsequence lengths of a[i..] and b[j..], filled from the ends. */
function lcsTable(a: readonly string[], b: readonly string[]): (i: number, j: number) => number {
  const width = b.length + 1
  const table = new Int32Array((a.length + 1) * width)
  const at = (i: number, j: number): number => table[i * width + j] ?? 0
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      table[i * width + j] = a[i] === b[j] ? at(i + 1, j + 1) + 1 : Math.max(at(i + 1, j), at(i, j + 1))
    }
  }
  return at
}

function appendPart(parts: DiffPart[], text: string, kind: DiffPart['kind']): void {
  const last = parts.at(-1)
  if (last?.kind === kind) last.text += text
  else parts.push({ text, kind })
}

/** `after` as parts: what it kept from `before`, what it added, and what it removed (in place). */
export function wordDiff(before: string, after: string): DiffPart[] {
  const a = tokens(before)
  const b = tokens(after)
  if (a.length > MAX_TOKENS || b.length > MAX_TOKENS) return [{ text: after, kind: 'added' }]
  return walk(a, b, lcsTable(a, b))
}

/** Walk both lists from the start, taking the common words and what each side has beside them. */
function walk(a: readonly string[], b: readonly string[], lcs: (i: number, j: number) => number): DiffPart[] {
  const parts: DiffPart[] = []
  const at = { i: 0, j: 0 }
  while (at.i < a.length || at.j < b.length) {
    const kind = nextKind(a, b, at, lcs)
    appendPart(parts, (kind === 'removed' ? a[at.i] : b[at.j]) ?? '', kind)
    at.i += kind === 'added' ? 0 : 1
    at.j += kind === 'removed' ? 0 : 1
  }
  return parts
}

function nextKind(
  a: readonly string[],
  b: readonly string[],
  { i, j }: { i: number; j: number },
  lcs: (i: number, j: number) => number,
): DiffPart['kind'] {
  if (i < a.length && j < b.length && a[i] === b[j]) return 'same'
  if (i >= a.length) return 'added'
  if (j >= b.length) return 'removed'
  return lcs(i, j + 1) >= lcs(i + 1, j) ? 'added' : 'removed'
}
