// The same ids, in any order
export const sameIds = <T>(a: readonly T[], b: readonly T[]): boolean =>
  a.length === b.length && a.every(item => b.includes(item))
