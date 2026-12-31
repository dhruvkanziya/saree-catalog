import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Anything starting with /api is passed on to the Python backend.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
})
