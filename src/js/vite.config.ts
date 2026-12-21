import { configDefaults, defineConfig } from 'vitest/config'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  // media-chrome's player controls are custom elements, not Vue components
  plugins: [vue({ template: { compilerOptions: { isCustomElement: tag => tag.startsWith('media-') } } })],
  base: '/',
  server: {
    // The model-tags test reads a Python file from src/py with ?raw
    fs: { allow: ['../..'] },
    proxy: {
      '/api': 'http://localhost:5000',
      '/video': 'http://localhost:5000',
      '/video-thumb': 'http://localhost:5000',
      '/image': 'http://localhost:5000',
    },
  },
  build: {
    outDir: 'dist', // src/js/dist, served by the API (and by nginx in the image)
    emptyOutDir: true,
  },
  test: {
    environment: 'jsdom',
    // A real origin: jsdom's native localStorage throws on the default
    // opaque about:blank origin, which raced our mock and failed tests.
    environmentOptions: { jsdom: { url: 'http://localhost/' } },
    globals: true,
    setupFiles: ['./src/__tests__/setup.ts'],
    exclude: [...configDefaults.exclude, 'e2e/**'], // Playwright's, run by `npm run e2e`
  },
})
