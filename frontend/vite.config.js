import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: {
    // In development the API runs separately under uvicorn; the browser still sees
    // one origin, so the session cookie and relative /api URLs work as in production.
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
  build: {
    // FastAPI serves this directory (app.frontend in backend/app/main.py), and on
    // Vercel its files are moved to the CDN.
    outDir: '../backend/dist',
    emptyOutDir: true,
  },
  test: { environment: 'node' },
})
