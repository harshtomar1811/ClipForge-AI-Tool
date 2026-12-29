import { fileURLToPath, URL } from 'node:url'

import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { loadEnv } from 'vite'
import { defineConfig } from 'vitest/config'

import { patientAgent } from './dev/patientAgent.ts'

export default defineConfig(({ mode }) => {
  // The backend and the frontend read the same .env file in the main folder.
  const env = loadEnv(mode, fileURLToPath(new URL('..', import.meta.url)), 'CLIPFORGE_')
  const apiPort = env.CLIPFORGE_API_PORT || '8000'
  const webPort = Number(env.CLIPFORGE_WEB_PORT || '5173')

  return {
    plugins: [react(), tailwindcss()],
    // Vite allows one server for each cache folder. The browser tests name a folder of their
    // own, so they can run while ClipForge is running.
    cacheDir: env.CLIPFORGE_VITE_CACHE || 'node_modules/.vite',
    resolve: {
      alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
    },
    // The page comes from the same computer, so one larger file costs no time.
    build: { chunkSizeWarningLimit: 1000 },
    server: {
      host: '127.0.0.1',
      port: webPort,
      strictPort: true,
      // The browser talks to one address only. Vite passes /api on to FastAPI.
      proxy: {
        '/api': {
          target: `http://127.0.0.1:${apiPort}`,
          changeOrigin: true,
          agent: patientAgent(),
          // One request, one connection.
          headers: { connection: 'close' },
        },
      },
    },
    test: {
      environment: 'jsdom',
      include: ['tests/**/*.test.{ts,tsx}'],
      setupFiles: ['tests/setup.ts'],
      restoreMocks: true,
    },
  }
})
