import react from '@vitejs/plugin-react'
import { defineConfig } from 'electron-vite'
import { resolve } from 'node:path'
import type { Plugin } from 'vite'

const app = (path: string) => resolve(import.meta.dirname, 'app', path)

/** The windows get nothing but the app's own files. While developing, Vite needs more than that. */
const policy: Plugin = {
  name: 'policy',
  apply: 'build',
  transformIndexHtml: () => [{
    tag: 'meta',
    attrs: {
      'http-equiv': 'Content-Security-Policy',
      content: "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'",
    },
    injectTo: 'head-prepend',
  }],
}

export default defineConfig({
  main: {
    build: { outDir: 'out/main', rolldownOptions: { input: app('main/index.ts') } },
  },
  preload: {
    build: {
      outDir: 'out/preload',
      // A preload script in a sandbox can't be a module.
      rolldownOptions: { input: app('preload/index.ts'), output: { format: 'cjs', entryFileNames: '[name].cjs' } },
    },
  },
  renderer: {
    root: app('renderer'),
    plugins: [react(), policy],
    build: {
      outDir: resolve(import.meta.dirname, 'out/renderer'),
      emptyOutDir: true,
      assetsInlineLimit: 0,
      minify: true,
      rolldownOptions: { input: { panel: app('renderer/panel.html'), dashboard: app('renderer/dashboard.html') } },
    },
  },
})
