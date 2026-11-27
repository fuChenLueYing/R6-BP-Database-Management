import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  build: {
    // Charts are route-lazy-loaded; the chart bundle is isolated from the initial shell.
    chunkSizeWarningLimit: 600,
  },
  server: {
    port: 4175,
    strictPort: true,
    watch: {
      ignored: [
        '**/backend/**',
        '**/artifacts/**',
        '**/runtime/**',
        '**/test-results/**',
        '**/playwright-report/**',
      ],
    },
  },
  preview: {
    port: 4175,
    strictPort: true,
  },
})
