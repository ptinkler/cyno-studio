import { createRouter, createWebHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'

declare module 'vue-router' {
  interface RouteMeta {
    title?: string
    fullBleed?: boolean
  }
}

const StudioView = () => import('../views/StudioView.vue')

// Studio IS the app and lives at the root. Its center panes are real paths so
// the browser back button returns you where you were. Static pane paths are
// matched ahead of the catch-all `/:id` thread route (vue-router ranks static
// segments above params), and thread ids are uuid hex so they never collide
// with a pane name. Every route renders StudioView, which reads the route to
// pick the pane. The backend serves index.html for any non-/api path, so these
// deep links survive a reload.
const page = (path: string, name: string, title: string): RouteRecordRaw => ({
  path,
  name,
  component: StudioView,
  meta: { title, fullBleed: true },
})

const routes: RouteRecordRaw[] = [
  page('/', 'studio', 'Cyno Studio'),
  page('/settings', 'studio-settings', 'Settings — Cyno Studio'),
  page('/tools', 'studio-tools', 'Tools & library — Cyno Studio'),
  page('/media', 'studio-media', 'Media — Cyno Studio'),
  page('/favourites', 'studio-favourites', 'Favourites — Cyno Studio'),
  page('/usage', 'studio-usage', 'Credit usage — Cyno Studio'),
  page('/characters', 'studio-characters', 'Characters — Cyno Studio'),
  page('/instructions', 'studio-instructions', 'Instructions — Cyno Studio'),
  page('/presets', 'studio-presets', 'Presets — Cyno Studio'),
  page('/requests', 'studio-requests', 'Request log — Cyno Studio'),
  page('/space/:spaceId', 'studio-space', 'Space — Cyno Studio'),
  page('/:id/:view(chat|gallery)?', 'studio-thread', 'Cyno Studio'),
  // Any stray old/unknown URL goes to Studio home.
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
})

router.beforeEach(to => {
  document.title = to.meta.title ?? 'Cyno Studio'
})

export default router
