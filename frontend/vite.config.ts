import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Let the phone reach the dev server through a cloudflared / ngrok HTTPS tunnel
    // (needed for microphone access). Vite blocks unknown hosts otherwise.
    allowedHosts: ['.trycloudflare.com', '.ngrok-free.app', '.ngrok.app', '.ngrok.io'],
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8006',
        changeOrigin: true,
      },
      '/ws': {
        target: 'ws://127.0.0.1:8006',
        ws: true,
      },
      '/health': {
        target: 'http://127.0.0.1:8006',
        changeOrigin: true,
      },
    },
  },
});
