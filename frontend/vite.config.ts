import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Client portal: npm run dev / dev:client → http://127.0.0.1:3002
// Admin portal:  npm run dev:admin       → http://127.0.0.1:3001
// Voice API owns :3000 — do not bind the CRM UI there.
export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    // Client portal — must stay on 3002 (Landing Web uses :5000; Voice API uses :3000)
    port: 3002,
    strictPort: true,
    proxy: {
      '/api': {
        // CRM API — use 8001 when a stale process still owns :8000
        target: 'http://127.0.0.1:8001',
        changeOrigin: true,
      },
      '/ws': {
        target: 'ws://127.0.0.1:8001',
        ws: true,
      },
    },
  },
})
