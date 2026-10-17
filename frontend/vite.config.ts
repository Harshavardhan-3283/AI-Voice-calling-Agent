import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Client portal: npm run dev      → http://127.0.0.1:3000
// Admin portal:  npm run dev:admin → http://127.0.0.1:3001
export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 3000,
    strictPort: true,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/ws': {
        target: 'ws://127.0.0.1:8000',
        ws: true,
      },
    },
  },
})
