import type { Directive } from 'vue'
import { ratioLabel } from '../utils/ratio'

// `v-ratio` on a box holding a picture or video: once that has loaded, its ratio ("16:9") shows in the box's corner
// on hover (`[data-ratio]` in style.css). The box needs a position.
const mediaIn = (el: HTMLElement): Element | null => el.querySelector('img, video')

function sizeOf(media: Element | null): [number, number] {
  if (media instanceof HTMLImageElement) return [media.naturalWidth, media.naturalHeight]
  if (media instanceof HTMLVideoElement) return [media.videoWidth, media.videoHeight]
  return [0, 0]
}

function label(el: HTMLElement): void {
  const ratio = ratioLabel(...sizeOf(mediaIn(el)))
  if (ratio) el.dataset['ratio'] = ratio
  else delete el.dataset['ratio']
}

export const vRatio: Directive<HTMLElement> = {
  mounted(el) {
    // These events don't bubble, so they're caught on the way down
    for (const event of ['load', 'loadedmetadata']) {
      el.addEventListener(
        event,
        e => {
          if (e.target === mediaIn(el)) label(el)
        },
        true,
      )
    }
    label(el)
  },
  updated: label,
}
