import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      // Local dev CORS proxy for Muro Box Open API (mirrors Cloudflare Worker in production)
      '/api/muro': {
        target: 'https://api.murobox.com',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api\/muro/, '/muro_api/v1'),
      },
    },
  },
});
