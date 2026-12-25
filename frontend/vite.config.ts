import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  define: { __BUILT__: JSON.stringify(new Date().toISOString()) }, // shown in the help and with errors
  test: { css: { include: /styles\.css/ } }, // colors.test.ts reads it, else it is empty in tests
  build: { assetsInlineLimit: 0 }, // the Content-Security-Policy does not allow data: fonts
  // The API compares Origin and Host, so the proxy must keep the original Host.
  server: { fs: { allow: ['.', '../docs/manual'] }, proxy: { '/api': { target: 'http://localhost:8000', changeOrigin: false } } },
})
