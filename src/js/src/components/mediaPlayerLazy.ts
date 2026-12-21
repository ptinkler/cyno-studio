import { defineAsyncComponent } from 'vue'

// The player (and media-chrome with it) loads on first use, so the main bundle stays small
export default defineAsyncComponent(() => import('./MediaPlayer.vue'))
