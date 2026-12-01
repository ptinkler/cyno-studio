import { inject } from 'vue'
import { chatModelsKey } from '../injection'
import { shortModel } from '../utils/format'

// A model's name as people read it ("GLM 5.3 Flash Uncensored", not "venice/glm-5-3-flash-uncensored"):
// its catalogue name without the provider in front, or the end of its id when the catalogue doesn't have it.
export function useModelName(): (id: string | null | undefined) => string {
  const catalogues = inject(chatModelsKey, { text: [], image: [], video: [], audio: [] })
  return id => {
    if (!id) return ''
    const all = [...catalogues.text, ...catalogues.image, ...catalogues.video, ...catalogues.audio]
    const name = all.find(m => m.id === id)?.name
    return name ? name.replace(/^[^:]+:\s*/, '') : shortModel(id)
  }
}
