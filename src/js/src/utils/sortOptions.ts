/** One order a ⇅ sort menu offers: `first` is the way it starts, `words` say each way ([ascending, descending]). */
export interface SortOption {
  by: string
  label: string
  first?: 'asc' | 'desc' | undefined
  words?: readonly [string, string] | undefined
}
