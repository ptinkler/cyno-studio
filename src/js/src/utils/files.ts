/**
 * The files picked in a file input, cleared so picking the same file again
 * fires `change` once more. Copied first: clearing empties the input's FileList.
 */
export function takeFiles(event: Event): File[] {
  const input = event.target
  if (!(input instanceof HTMLInputElement)) return []
  const files = [...(input.files ?? [])]
  input.value = ''
  return files
}

/** The images among a paste or drop's files (a pasted screenshot arrives as a file, not as text). */
export const imagesIn = (files: Iterable<File> | null | undefined): File[] =>
  [...(files ?? [])].filter(f => f.type.startsWith('image/'))

/** Whether a file input's `accept` ("image/png,image/*,.zip") lets this file in. */
export function accepts(accept: string, file: File): boolean {
  const name = file.name.toLowerCase()
  return accept
    .split(',')
    .map(a => a.trim().toLowerCase())
    .some(a =>
      a.startsWith('.') ? name.endsWith(a) : a.endsWith('/*') ? file.type.startsWith(a.slice(0, -1)) : file.type === a,
    )
}
