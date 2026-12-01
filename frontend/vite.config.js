import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: {
    // In development, send /api calls to the FastAPI server.
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
  build: {
    // FastAPI serves the build from here (see backend/app/main.py).
    outDir: '../backend/dist',
    emptyOutDir: true,
  },
  test: { environment: 'node' },
})
