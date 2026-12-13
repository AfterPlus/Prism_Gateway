import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// During `npm run dev`, forward /admin calls to the gateway so the browser sees one origin (no CORS).
export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/admin': 'http://127.0.0.1:8080' } },
})
