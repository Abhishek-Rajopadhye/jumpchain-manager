import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

// Where the dev server proxies /api. Inside Docker Compose the API is the `api` service;
// for local (non-Docker) development run:  VITE_PROXY_TARGET=http://localhost:8000 npm run dev
const proxyTarget = process.env.VITE_PROXY_TARGET ?? 'http://api:8000'

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { '@': `${import.meta.dirname}/src` },
  },
  build: {
    rolldownOptions: {
      output: {
        // Long-lived vendor chunks cache well across deploys; app code changes far more often.
        codeSplitting: {
          groups: [
            { name: 'vendor-react', test: /node_modules[\\/](react|react-dom|react-router|scheduler)[\\/]/ },
            { name: 'vendor-mui',   test: /node_modules[\\/](@mui|@emotion)[\\/]/ },
          ],
        },
      },
    },
  },
  server: {
    host: '0.0.0.0',
    port: 5173,
    proxy: {
      '/api': { target: proxyTarget, changeOrigin: true },
      '/health': { target: proxyTarget, changeOrigin: true },
    },
  },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.{ts,tsx}'],
  },
})
