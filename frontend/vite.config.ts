import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  // The API compares Origin and Host, so the proxy must keep the original Host.
  server: { proxy: { '/api': { target: 'http://localhost:8000', changeOrigin: false } } },
})
