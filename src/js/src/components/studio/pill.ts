/** One choice in a row of pills: its words, or an icon named by them. */
export interface Pill {
  id: string
  label: string
  icon?: string | undefined
}
