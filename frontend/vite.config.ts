import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

// Client portal: npm run dev / dev:client → http://127.0.0.1:3002
// Admin portal:  npm run dev:admin       → http://127.0.0.1:3001
// Voice API owns :3000 — do not bind the CRM UI there.
export default defineConfig(({ mode }) => {
  // CRM API port, same variable as backend/run.py (default 8000). When run.py falls back to
  // 8001 because a stale process still owns :8000, set CRM_API_PORT=8001 in frontend/.env.
  const env = loadEnv(mode, process.cwd(), '')
  const crmApiPort = env.CRM_API_PORT || '8000'
  const devHost = (env.VITE_DEV_HOST || '127.0.0.1').trim()
  return {
    plugins: [react()],
    server: {
      host: devHost,
      // Client portal — must stay on 3002 (Landing Web uses :5000; Voice API uses :3000)
      port: 3002,
      strictPort: true,
      fs: {
        strict: true,
      },
      proxy: {
        '/api': {
          target: `http://127.0.0.1:${crmApiPort}`,
          changeOrigin: true,
        },
        '/embed': {
          target: `http://127.0.0.1:${crmApiPort}`,
          changeOrigin: true,
        },
        '/ws': {
          target: `ws://127.0.0.1:${crmApiPort}`,
          ws: true,
        },
      },
    },
  }
})
