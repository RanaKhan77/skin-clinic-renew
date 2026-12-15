/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The screens call the API only at the relative path /api/v1 (TR-FE-03). In development Vite
// passes /api to the API server on port 8030; behind the web server its proxy does the same.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5180,
    strictPort: true,
    proxy: { '/api': { target: 'http://127.0.0.1:8030' } },
  },
  preview: { port: 5180, strictPort: true, proxy: { '/api': { target: 'http://127.0.0.1:8030' } } },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
    css: false,
  },
})
