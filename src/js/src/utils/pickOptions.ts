/** One choice in a PickMenu. */
export interface PickOption<T> {
  value: T
  label: string
}

/** A list as PickMenu choices, after one for '' (left on the default). */
export const withDefault = <T extends string | number>(
  label: string,
  values: readonly T[],
  labelOf: (value: T) => string = String,
): PickOption<T | ''>[] => [{ value: '', label }, ...values.map(value => ({ value, label: labelOf(value) }))]
